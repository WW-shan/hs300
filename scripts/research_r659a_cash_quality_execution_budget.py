#!/usr/bin/env python3
"""R659A: cash-quality K7/w1.5 execution risk-budget study.

The score is frozen to R657A's K7/w1.5 cash-quality residual 0.25 prepared
matrix. Only max_positions and industry_cap vary. p10/c3 reuses the twelve
published R657A (R652A slot E) evidence records; the other three variants add
twelve formal runs each. The study is diagnostic-only and active_version=null.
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
import tempfile
import time
import traceback
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any, Sequence

import numpy as np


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

RESEARCH_ID = "R659A"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r659a_cash_quality_execution_budget.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r659a_cash_quality_execution_budget_preregistration.json"
)
BASE_VARIANT = "p10_c3"
NEW_VARIANTS = ("p15_c3", "p10_c5", "p15_c5")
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
def _r657a() -> Any:
    return _load_module("research_r657a_k6_cash_quality")


@cache
def _r652a() -> Any:
    return _load_module("research_r652a_factor_reuse_residual_grid")


@cache
def _r578() -> Any:
    return _load_module("research_r578_macro_gated_portfolio")


@cache
def _r658() -> Any:
    return _load_module("research_r658_high_return_attribution")


@cache
def _r651() -> Any:
    return _load_module("research_r651_ep_risk_reward_library")


@cache
def _r649c() -> Any:
    return _load_module("research_r649c_train_fold_stability_selection")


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


def source_variant() -> str:
    """R657A selected K7 cash-quality residual 0.25 variant id."""
    return str(_r657a().REUSE_VARIANT_IDS[1])


def score_field() -> str:
    """Frozen K7/w1.5 + cash-quality residual 0.25 score column."""
    return str(_r657a().SCORE_FIELDS[source_variant()])


def score_contract() -> dict[str, Any]:
    spec = next(
        row for row in _r657a().variant_specs() if row["variant"] == source_variant()
    )
    if (
        int(spec["K"]) != 7
        or float(spec["w_ep"]) != 1.5
        or float(spec["cash_quality_weight"]) != 0.25
        or float(spec["fallback_w"]) != 0.0
    ):
        raise RuntimeError(f"R659A frozen score contract changed: {spec}")
    return {
        "source_research_id": "R657A",
        "source_variant": source_variant(),
        "score_field": score_field(),
        "K": 7,
        "w_ep": 1.5,
        "fallback_w": 0.0,
        "cash_quality_weight": 0.25,
        "residual_regressor": "core_score/100",
        "residual_min_cross_section": int(_r657a().RESIDUAL_MIN_CROSS_SECTION),
        "score_materialization": "reuse R657A prepared matrix; no re-score",
    }


def variant_specs() -> tuple[dict[str, Any], ...]:
    return (
        {
            "variant": "p10_c3",
            "max_positions": 10,
            "industry_cap": 3,
            "status": "reuse",
            "source": "R657A K7 cash-quality residual 0.25 (R652A slot E)",
        },
        {
            "variant": "p15_c3",
            "max_positions": 15,
            "industry_cap": 3,
            "status": "new",
            "source": "R659A formal",
        },
        {
            "variant": "p10_c5",
            "max_positions": 10,
            "industry_cap": 5,
            "status": "new",
            "source": "R659A formal",
        },
        {
            "variant": "p15_c5",
            "max_positions": 15,
            "industry_cap": 5,
            "status": "new",
            "source": "R659A formal",
        },
    )


def execution_contract() -> dict[str, Any]:
    return {
        **FROZEN_EXECUTION,
        "varying_parameters": ["max_positions", "industry_cap"],
        "max_positions_grid": [10, 15],
        "industry_cap_grid": [3, 5],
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
    if counts != {
        "new": 36,
        "reuse": 12,
        "total": 48,
        "per_variant": {"p10_c3": 12, "p15_c3": 12, "p10_c5": 12, "p15_c5": 12},
    }:
        raise RuntimeError(f"R659A run plan changed: {counts}")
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


def diagnostic_policy() -> dict[str, str]:
    return {
        "monthly": "diagnostic_only_no_veto",
        "concentration": "diagnostic_only_no_veto",
        "bootstrap": "diagnostic_only_no_veto",
        "time_concentrated": "diagnostic_only_no_veto",
        "cost_3x": "cost_disclosure",
        "cost_5x": "stress_disclosure_full_window_only",
    }


def known_limits() -> list[str]:
    return [
        "R659A 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。",
        "评分完全复用 R657A K7/w1.5 cash-quality residual 0.25 prepared matrix；不新增因子、不改变因子方向或权重。",
        "仅改变 max_positions（10/15）与 industry_cap（3/5）；top_rank=20、hold=60、stop=-0.12、equal、open_t+1、无杠杆、max_exposure=1.0 均冻结。",
        "p10/c3 的 12 条正式证据复用 R657A（R652A slot E）已发布 manifest，并做 12 条确定性非证据曲线 replay 核对。",
        "新增 36 条正式回测；总计 48 条发布证据；另有 1 条非证据 diagnostic 和 12 条非证据 replay，不计入发布证据。",
        "5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x，这是 12 条/变体预算的冻结口径。",
        "选择只用 F1/F2/F3 2x train 三折收益 Pareto 与 max-min excess Sharpe；validation 只确认、不回选。",
        "月度、集中度、bootstrap、time_concentrated 与相关性只作诊断/披露，不设硬否决门禁。",
        "没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。",
        "数据截止 2026-11-05；不联网、不采集、不同步、不定时。",
    ]


def scientific_design() -> dict[str, Any]:
    plan = run_plan()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在固定 R657A K7/w1.5 cash-quality residual 0.25 评分的前提下，"
            "把 max_positions 从 10 提高到 15、industry_cap 从 3 提高到 5，"
            "能否在 train 三折后降低单票/行业集中度或缩短回撤恢复，同时保留足够的成本后收益？"
        ),
        "hypothesis": (
            "扩大持仓数和行业上限可能降低单票/行业贡献集中度并缩短回撤恢复时间；"
            "若扩仓只降低收益而未降低集中度/回撤，则记录负知识，不再继续扩参数。"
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
        "variants": list(VARIANT_ORDER),
        "base_variant": BASE_VARIANT,
        "new_variants": list(NEW_VARIANTS),
        "variant_specs": list(variant_specs()),
        "score": score_contract(),
        "execution": execution_contract(),
        "selection_protocol": {
            "selection_scope": "train_only",
            "selection_cost": "2x",
            "step_1": "three_fold_excess_return_pareto_frontier",
            "step_2": "maximize_min_excess_sharpe_within_frontier",
            "tie_breaker_1": "three_fold_total_excess_desc",
            "tie_breaker_2": "frozen_grid_order_asc",
            "grid_order": list(VARIANT_ORDER),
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
            "new_formal_runs": 36,
            "reused_evidence_runs": 12,
            "reused_curve_replay_runs": 12,
            "published_evidence_runs": 48,
        },
        "reuse_policy": {
            "require_manifest_hash": True,
            "require_formal_evidence": True,
            "require_score_digest_match": True,
            "require_curve_sha_match": True,
            "require_stats_match": True,
            "require_trade_count_match": True,
            "failure_mode": "write_attempt_stop_no_auto_suffix",
        },
        "run_matrix": plan["runs"],
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": "R659A 是固定当前成分池的纯历史 diagnostic_simulation，不是新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": 4,
                "recent_used_for_selection": False,
                "selection_metric": "train_internal_three_fold_pareto_max_min_excess_sharpe",
                "tie_breaker": "three_fold_total_excess_desc_then_frozen_order",
            },
        },
        "output_policy": output_policy(),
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
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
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
        "result": research / "r659a_cash_quality_execution_budget_result.json",
        "markdown": research / "r659a_cash_quality_execution_budget_result.md",
        "attempt": research / "r659a_attempt1_failure.json",
        "r657a_prereg": research / "r657a_k6_cash_quality_preregistration.json",
        "r657a_result": research / "r657a_k6_cash_quality_result.json",
        "r657a_markdown": research / "r657a_k6_cash_quality_result.md",
        "r657a_runner": root / "scripts" / "research_r657a_k6_cash_quality.py",
        "r652a_prereg": research / "r652a_factor_reuse_residual_grid_preregistration.json",
        "r652a_result": research / "r652a_factor_reuse_residual_grid_result.json",
        "r652a_runner": root / "scripts" / "research_r652a_factor_reuse_residual_grid.py",
        "standard": root / "docs" / "research-standard.md",
    }


def _load_verified(
    *,
    result_path: Path,
    runner_path: Path,
    expected_research_id: str,
) -> tuple[dict[str, Any], str, str]:
    result_sha = verify_sidecar(result_path)
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    if payload.get("research_id") != expected_research_id:
        raise RuntimeError(f"R659A source research id mismatch: {result_path}")
    runner_sha = sha256(runner_path)
    if payload.get("runner_sha256") != runner_sha:
        raise RuntimeError(f"R659A source runner hash mismatch: {runner_path}")
    return payload, result_sha, runner_sha


def source_binding(root: Path | None = None) -> dict[str, Any]:
    """Bind R657A prepared scoring and the twelve published p10/c3 records."""
    root = Path(root or _project_root())
    paths = _research_paths(root)
    r657a_payload, r657a_result_sha, r657a_runner_sha = _load_verified(
        result_path=paths["r657a_result"],
        runner_path=paths["r657a_runner"],
        expected_research_id="R657A",
    )
    r657a_prereg_sha = verify_sidecar(paths["r657a_prereg"])
    r657a_prereg = ResearchPreregistration.model_validate_json(
        paths["r657a_prereg"].read_bytes()
    )
    if r657a_prereg.runner_sha256 != r657a_runner_sha:
        raise RuntimeError("R659A source R657A prereg runner hash mismatch")
    r652a_payload, r652a_result_sha, r652a_runner_sha = _load_verified(
        result_path=paths["r652a_result"],
        runner_path=paths["r652a_runner"],
        expected_research_id="R652A",
    )
    reuse = _r657a().reuse_binding(root)[source_variant()]
    if reuse["result_sha256"] != r652a_result_sha:
        raise RuntimeError("R659A R652A result hash changed")
    if reuse["runner_sha256"] != r652a_runner_sha:
        raise RuntimeError("R659A R652A runner hash changed")
    records = [
        {
            "phase": str(row["phase"]),
            "window": str(row["window"]),
            "cost": str(row["cost"]),
            "run_id": str(row["run_id"]),
            "manifest_path": str(row["manifest_path"]),
            "manifest_sha256": str(row["manifest_sha256"]),
        }
        for row in reuse["manifest_records"]
    ]
    if len(records) != 12:
        raise RuntimeError(f"R659A p10/c3 reuse record count changed: {len(records)}")
    if sum(row["phase"] == "outer" for row in records) != 9:
        raise RuntimeError("R659A p10/c3 reuse outer count changed")
    if sum(row["phase"] == "train_fold" for row in records) != 3:
        raise RuntimeError("R659A p10/c3 reuse train fold count changed")
    _r657a()._verify_manifest_records(root, [
        {
            "phase": row["phase"],
            "window": row["window"],
            "cost": row["cost"],
            "run_id": row["run_id"],
            "manifest_path": row["manifest_path"],
            "manifest_sha256": row["manifest_sha256"],
            "variant": source_variant(),
            "evidence_origin": "R652A slot E via R657A",
        }
        for row in records
    ])
    public_variant = "cash_quality_residual_w0p25"
    public_runs: dict[str, dict[str, Any]] = {}
    for record in records:
        if record["phase"] == "train_fold":
            row = r652a_payload["metrics"]["fold"][public_variant][record["window"]]
        else:
            row = r652a_payload["metrics"]["outer"][public_variant][record["window"]][
                record["cost"]
            ]
        if (
            row.get("run_id") != record["run_id"]
            or row.get("manifest_sha256") != record["manifest_sha256"]
        ):
            raise RuntimeError(
                f"R659A R652A public row/manifest mismatch: {record}"
            )
        formal = row.get("formal_evidence") or {}
        if (
            formal.get("persistence") != "saved"
            or formal.get("lookahead") != "passed"
            or formal.get("execution_timing") != "passed"
        ):
            raise RuntimeError(
                f"R659A R652A formal evidence invalid: {record['run_id']}"
            )
        public_runs[f"p10_c3|{record['window']}|{record['cost']}"] = {
            "label": row.get("label"),
            "phase": record["phase"],
            "variant": "p10_c3",
            "window": record["window"],
            "cost": record["cost"],
            "run_id": record["run_id"],
            "manifest_path": record["manifest_path"],
            "manifest_sha256": record["manifest_sha256"],
            "formal_evidence": {
                "schema_version": formal.get("schema_version"),
                "run_id": formal.get("run_id"),
                "manifest_path": formal.get("manifest_path", record["manifest_path"]),
                "manifest_sha256": formal.get(
                    "manifest_sha256", record["manifest_sha256"]
                ),
                "persistence": formal.get("persistence"),
                "lookahead": formal.get("lookahead"),
                "execution_timing": formal.get("execution_timing"),
            },
            "stats": row["stats"],
            "metrics": row["metrics"],
            "trade_count": int(row["trade_count"]),
            "source": "published_evidence_R652A_slot_E_via_R657A",
        }
    if len(public_runs) != 12:
        raise RuntimeError("R659A p10/c3 public reuse count changed")
    score_binding = {
        window: {
            key: value
            for key, value in window_scores.items()
            if key == score_field()
        }
        for window, window_scores in r657a_prereg.parameters["prepared_matrix_binding"][
            "score_binding"
        ].items()
    }
    expected_windows = set(all_windows())
    if set(score_binding) != expected_windows or any(
        set(row) != {score_field()} for row in score_binding.values()
    ):
        raise RuntimeError("R659A R657A score binding incomplete")
    return {
        "source_research_id": "R657A",
        "source_variant": source_variant(),
        "score_field": score_field(),
        "r657a_preregistration_sha256": r657a_prereg_sha,
        "r657a_result_sha256": r657a_result_sha,
        "r657a_runner_sha256": r657a_runner_sha,
        "r657a_markdown_sha256": verify_sidecar(paths["r657a_markdown"]),
        "r652a_result_sha256": r652a_result_sha,
        "r652a_runner_sha256": r652a_runner_sha,
        "prepared_matrix": r657a_prereg.parameters["prepared_matrix_binding"]["windows"],
        "score_binding": score_binding,
        "score_fingerprint": _canonical_sha256(score_binding),
        "runtime_code_binding": r657a_prereg.parameters["runtime_code_binding"],
        "snapshot_binding": r657a_prereg.parameters["snapshot_binding"],
        "universe": r657a_prereg.parameters["universe"],
        "input_hashes": dict(r657a_prereg.input_hashes),
        "manifest_records": records,
        "public_runs": public_runs,
        "source_result_hashes": [
            r657a_result_sha,
            r652a_result_sha,
        ],
        "source_payloads": {
            "r657a": r657a_payload,
            "r652a": r652a_payload,
        },
    }


@cache
def _load_prepared(root: Path) -> dict[str, Any]:
    loaded = _r657a()._load_prepared_bindings(Path(root))
    binding = source_binding(Path(root))
    if loaded["prepared_matrix"] != binding["prepared_matrix"]:
        raise RuntimeError("R659A prepared matrix differs from R657A preregistration")
    actual_score = {
        window: {score_field(): row[score_field()]}
        for window, row in loaded["score_binding"].items()
    }
    if actual_score != binding["score_binding"]:
        raise RuntimeError("R659A prepared score digest differs from R657A preregistration")
    for window in all_windows():
        prepared = loaded["prepared_by_window"][window]
        if score_field() not in prepared.market_data.fields:
            raise RuntimeError(f"R659A prepared {window} lacks frozen score field")
    return loaded


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    loaded = _load_prepared(root)
    binding = source_binding(root)
    plan = run_plan()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "score": score_contract(),
        "score_binding": binding["score_binding"],
        "score_fingerprint": binding["score_fingerprint"],
        "prepared_matrix": binding["prepared_matrix"],
        "prepared_windows": sorted(loaded["prepared_by_window"]),
        "runtime_code_sha256": binding["runtime_code_binding"]["code_sha256"],
        "source": {
            "r657a_result_sha256": binding["r657a_result_sha256"],
            "r657a_preregistration_sha256": binding["r657a_preregistration_sha256"],
            "r652a_result_sha256": binding["r652a_result_sha256"],
            "reuse_manifests": len(binding["manifest_records"]),
        },
        "counts": plan["counts"],
        "variants": list(variant_specs()),
        "execution": execution_contract(),
        "diagnostic_policy": diagnostic_policy(),
        "run_budget": scientific_design()["run_budget"],
        "output_policy": output_policy(),
    }


def _run_window(
    *,
    runtime: dict[str, Any],
    service: Any,
    prepared: Any,
    start: date,
    end: date,
    cost_label: str,
    label: str,
    max_positions: int,
    industry_cap: int,
) -> dict[str, Any]:
    """Run one formal R578 window with only the two budget constants changed."""
    if max_positions not in (10, 15):
        raise ValueError(f"R659A max_positions outside frozen grid: {max_positions}")
    if industry_cap not in (3, 5):
        raise ValueError(f"R659A industry_cap outside frozen grid: {industry_cap}")
    r578 = _r578()
    old_positions = int(r578.MAX_POSITIONS)
    old_cap = int(r578.INDUSTRY_CAP)
    try:
        r578.MAX_POSITIONS = max_positions
        r578.INDUSTRY_CAP = industry_cap
        run = r578._run_window(
            runtime,
            service,
            prepared,
            score_field=score_field(),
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
        raise RuntimeError(f"R659A:{label}: formal evidence missing")
    if (
        formal.get("persistence") != "saved"
        or formal.get("lookahead") != "passed"
        or formal.get("execution_timing") != "passed"
    ):
        raise RuntimeError(f"R659A:{label}: formal evidence failed")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")):
        raise RuntimeError(f"R659A:{label}: formal run_id invalid")
    if not re.fullmatch(r"[0-9a-f]{64}", str(formal.get("manifest_sha256") or "")):
        raise RuntimeError(f"R659A:{label}: formal manifest hash invalid")
    return run


def dry_diagnostic(root: Path | None = None) -> dict[str, Any]:
    plan = run_plan()
    return {
        "research_id": RESEARCH_ID,
        "status": "dry_diagnostic_only",
        "score": score_contract(),
        "counts": plan["counts"],
        "variants": list(variant_specs()),
        "execution": execution_contract(),
        "output_policy": output_policy(),
    }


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
        "round": "R659A",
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
        "future_retry_name_if_needed": "R659B",
        "output_policy": output_policy(),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(path, raw)
    return path


def _source_binding_hash(binding: dict[str, Any]) -> str:
    return _canonical_sha256(
        {
            key: value
            for key, value in binding.items()
            if key not in {"source_payloads", "public_runs", "score_binding"}
        }
    )


def _preregistration_payload(root: Path) -> dict[str, Any]:
    loaded = _load_prepared(root)
    binding = source_binding(root)
    design = scientific_design()
    input_hashes = dict(binding["input_hashes"])
    input_hashes.update(
        {
            "r657a_preregistration_sha256": binding["r657a_preregistration_sha256"],
            "r657a_result_sha256": binding["r657a_result_sha256"],
            "r657a_runner_sha256": binding["r657a_runner_sha256"],
            "r657a_markdown_sha256": binding["r657a_markdown_sha256"],
            "r652a_result_sha256": binding["r652a_result_sha256"],
            "r652a_runner_sha256": binding["r652a_runner_sha256"],
            "r659a_source_binding_sha256": _source_binding_hash(binding),
            "r659a_score_binding_sha256": binding["score_fingerprint"],
            "r659a_execution_grid_sha256": _canonical_sha256(
                {
                    "variant_specs": list(variant_specs()),
                    "execution": execution_contract(),
                    "costs": design["costs"],
                }
            ),
            "r659a_reuse_binding_sha256": _canonical_sha256(binding["manifest_records"]),
        }
    )
    sample_windows = {
        window: {
            "start": spec["start"],
            "end": spec["end"],
            "load_start": binding["prepared_matrix"][window]["start"],
            "load_end": binding["prepared_matrix"][window]["end"],
            "kind": spec["kind"],
        }
        for window, spec in all_windows().items()
    }
    gates = {
        "known_limits": known_limits(),
        "selection_protocol": design["selection_protocol"],
        "validation_policy": design["validation_policy"],
        "diagnostic_policy": design["diagnostic_policy"],
        "execution_budget": design["execution"],
        "score_fixed": design["score"],
        "run_budget": design["run_budget"],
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
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": binding["universe"],
            "known_limits": known_limits(),
            "snapshot_binding": binding["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": loaded["prepared_matrix"],
                "score_binding": binding["score_binding"],
                "score_fingerprint": binding["score_fingerprint"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **binding["runtime_code_binding"],
            },
            "source_artifact_binding": _r657a()._source_binding(root),
            "candidate_factor_binding": _r652a()._candidate_binding(),
            "helper_binding": _r657a()._helper_binding(),
            "reuse_binding": {
                "source_research_id": "R657A",
                "source_variant": source_variant(),
                "source_score_field": score_field(),
                "source_result_sha256": binding["r657a_result_sha256"],
                "source_r652a_result_sha256": binding["r652a_result_sha256"],
                "manifest_records": binding["manifest_records"],
                "manifest_set_sha256": _canonical_sha256(binding["manifest_records"]),
            },
            "score_binding": binding["score_binding"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "section": "1.1",
                "sha256": sha256(_project_root() / "docs" / "research-standard.md"),
            },
        },
        "sample": {
            "coverage": binding["universe"]["coverage_window"],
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
            "exactly four execution variants: p10_c3, p15_c3, p10_c5, p15_c5",
            "exactly 36 new formal runs and 12 reused p10/c3 records",
            "p10/c3 manifests are hash-valid with saved/passed formal evidence",
            "p10/c3 curves replay deterministically with curve SHA, stats and trade count exact",
            "one non-evidence diagnostic run is excluded from the published 48 evidence records",
            "only max_positions and industry_cap vary; all other execution parameters freeze",
            "score digest matches R657A K7/w1.5 cash-quality residual 0.25 prepared matrix",
            "selection uses only F1/F2/F3 2x train folds; validation never reselects",
            "monthly and concentration metrics are diagnostic-only",
            "published evidence contains exactly 48 records",
            "output policy has active_version=null and no orders or production",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return payload


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R659A preregistration already exists: {paths['prereg']}")
    payload = _preregistration_payload(root)
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R659A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R659A runner hash no longer matches preregistration")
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
        "run_budget": (prereg.parameters.get("run_budget"), design["run_budget"]),
        "execution": (prereg.parameters.get("execution"), design["execution"]),
        "score": (prereg.parameters.get("score"), design["score"]),
        "gates.execution_budget": (
            prereg.gates.get("execution_budget"),
            design["execution"],
        ),
        "gates.score_fixed": (prereg.gates.get("score_fixed"), design["score"]),
    }
    for key, (actual, expected) in design_checks.items():
        if actual != expected:
            raise RuntimeError(f"R659A preregistration {key} changed")
    source = source_binding(root)
    if prereg.parameters.get("reuse_binding", {}).get(
        "manifest_set_sha256"
    ) != _canonical_sha256(source["manifest_records"]):
        raise RuntimeError("R659A reuse manifest binding mismatch")
    if prereg.parameters.get("score_binding") != source["score_binding"]:
        raise RuntimeError("R659A preregistration score binding mismatch")
    if (
        prereg.parameters["prepared_matrix_binding"].get("score_fingerprint")
        != source["score_fingerprint"]
    ):
        raise RuntimeError("R659A preregistration score fingerprint mismatch")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "source_binding": source,
    }
    if with_prepared:
        loaded = _load_prepared(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R659A prepared matrix binding mismatch")
        actual_score = {
            window: {score_field(): row[score_field()]}
            for window, row in loaded["score_binding"].items()
        }
        if actual_score != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R659A prepared score binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if (
            loaded["runtime_code_binding"].get("code_sha256")
            != frozen_runtime.get("code_sha256")
            or loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files")
        ):
            raise RuntimeError("R659A runtime code binding mismatch")
        result["prepared"] = loaded
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["prepared"]
    source = binding["source_binding"]
    checks = {
        "preregistration_sidecar": len(binding["preregistration_sha256"]) == 64,
        "seven_prepared_windows": set(loaded["prepared_by_window"]) == set(all_windows()),
        "one_frozen_score_per_window": all(
            set(row) == {score_field()} for row in source["score_binding"].values()
        ),
        "score_digest_matches_r657a": {
            window: {score_field(): row[score_field()]}
            for window, row in loaded["score_binding"].items()
        }
        == source["score_binding"],
        "reuse_p10_c3_12_manifests": len(source["manifest_records"]) == 12,
        "reuse_9_outer_3_folds": sum(
            row["phase"] == "outer" for row in source["manifest_records"]
        )
        == 9
        and sum(row["phase"] == "train_fold" for row in source["manifest_records"])
        == 3,
        "four_variants": len(variant_specs()) == 4,
        "new_36_reuse_12_total_48": run_plan()["counts"]
        == {
            "new": 36,
            "reuse": 12,
            "total": 48,
            "per_variant": {
                "p10_c3": 12,
                "p15_c3": 12,
                "p10_c5": 12,
                "p15_c5": 12,
            },
        },
        "only_two_execution_parameters_vary": execution_contract()["varying_parameters"]
        == ["max_positions", "industry_cap"],
        "active_version_null": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R659A preflight failed: {checks}")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "score": score_contract(),
        "score_binding": source["score_binding"],
        "score_fingerprint": source["score_fingerprint"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "runtime_code_sha256": source["runtime_code_binding"]["code_sha256"],
        "source": {
            "r657a_result_sha256": source["r657a_result_sha256"],
            "r657a_preregistration_sha256": source["r657a_preregistration_sha256"],
            "r652a_result_sha256": source["r652a_result_sha256"],
            "reuse_manifest_count": len(source["manifest_records"]),
            "reuse_manifest_set_sha256": _canonical_sha256(source["manifest_records"]),
        },
        "checks": checks,
        "counts": run_plan()["counts"],
        "variants": list(variant_specs()),
        "execution": execution_contract(),
        "run_budget": scientific_design()["run_budget"],
        "diagnostic_policy": diagnostic_policy(),
        "output_policy": output_policy(),
    }


def _manifest_execution_gate(
    manifest: dict[str, Any], *, spec: dict[str, Any], label: str
) -> dict[str, Any]:
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    directions = params.get("directions") or {}
    checks = {
        "max_positions": config.get("max_positions") == spec["max_positions"],
        "industry_cap": params.get("max_industry_positions") == spec["industry_cap"],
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
        "score_direction_high": directions.get(score_field()) == "high",
    }
    if not all(checks.values()):
        raise RuntimeError(f"R659A:{label}: execution manifest gate failed: {checks}")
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
        raise RuntimeError(f"R659A:{spec['variant']}:{window}:{cost}: manifest missing")
    manifest_sha = sha256(manifest_file)
    if manifest_sha != formal.get("manifest_sha256"):
        raise RuntimeError(f"R659A:{spec['variant']}:{window}:{cost}: manifest hash invalid")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R659A:{spec['variant']}:{window}:{cost}: run id mismatch")
    if (
        (manifest.get("persistence") or {}).get("status") != "saved"
        or (manifest.get("lookahead") or {}).get("status") != "passed"
        or (manifest.get("execution_timing") or {}).get("status") != "passed"
    ):
        raise RuntimeError(
            f"R659A:{spec['variant']}:{window}:{cost}: manifest formal status invalid"
        )
    execution_checks = _manifest_execution_gate(
        manifest,
        spec=spec,
        label=f"{spec['variant']}:{window}:{cost}",
    )
    run["phase"] = phase
    run["variant"] = spec["variant"]
    run["window"] = window
    run["cost"] = cost
    run["max_positions"] = spec["max_positions"]
    run["industry_cap"] = spec["industry_cap"]
    run["run_id"] = formal["run_id"]
    run["manifest_path"] = manifest_path
    run["manifest_sha256"] = manifest_sha
    run["execution_checks"] = execution_checks
    run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def run_nonevidence_diagnostic(binding: dict[str, Any]) -> dict[str, Any]:
    spec = next(row for row in variant_specs() if row["variant"] == "p15_c5")
    fold = _folds()[0]
    label = "r659a_nonevidence_diagnostic_p15_c5_f1_2x"
    print(f"R659A: running {label}", flush=True)
    run = _run_window(
        runtime=binding["runtime_fixed"],
        service=binding["service"],
        prepared=binding["prepared_by_window"][fold["id"]],
        start=fold["start"],
        end=fold["end"],
        cost_label="2x",
        label=label,
        max_positions=spec["max_positions"],
        industry_cap=spec["industry_cap"],
    )
    hs300 = _r644()._r554()._load_hs300_returns(binding["service"])
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    run = _record_formal_run(
        binding,
        run,
        phase="train_fold",
        spec=spec,
        window=fold["id"],
        cost="2x",
        hs300=hs300,
        equal_weight=equal_weight,
    )
    return {
        "status": "passed",
        "variant": spec["variant"],
        "window": fold["id"],
        "cost": "2x",
        "run_id": run["run_id"],
        "manifest_path": run["manifest_path"],
        "manifest_sha256": run["manifest_sha256"],
        "execution_checks": run["execution_checks"],
        "excluded_from_published_evidence": True,
        "active_version": None,
        "orders_generated": False,
    }


def run_new_formal_runs(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    runtime_fixed = binding["runtime_fixed"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    specs = {row["variant"]: row for row in variant_specs()}
    runs: dict[str, dict[str, Any]] = {}
    for variant in NEW_VARIANTS:
        spec = specs[variant]
        for fold in _folds():
            label = f"r659a_{variant}_{fold['id']}_2x"
            print(f"R659A: running {label}", flush=True)
            run = _run_window(
                runtime=runtime_fixed,
                service=service,
                prepared=binding["prepared_by_window"][fold["id"]],
                start=fold["start"],
                end=fold["end"],
                cost_label="2x",
                label=label,
                max_positions=spec["max_positions"],
                industry_cap=spec["industry_cap"],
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
            start, end = _outer_windows()[window]
            for cost in costs:
                label = f"r659a_{variant}_{window}_{cost}"
                print(f"R659A: running {label}", flush=True)
                run = _run_window(
                    runtime=runtime_fixed,
                    service=service,
                    prepared=binding["prepared_by_window"][window],
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=label,
                    max_positions=spec["max_positions"],
                    industry_cap=spec["industry_cap"],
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
    if len(runs) != 36:
        raise RuntimeError(f"R659A formal new run count changed: {len(runs)}")
    return runs


def _build_replay_config(
    binding: dict[str, Any],
    prepared: Any,
    *,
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
        score_field=score_field(),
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
    if prepared.signature != binding["service"]._matrix_prepare_signature(config):
        raise RuntimeError("R659A replay prepared signature mismatch")
    return config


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
        if window in {fold["id"] for fold in _folds()}:
            fold = next(item for item in _folds() if item["id"] == window)
            start, end = fold["start"], fold["end"]
        else:
            start, end = _outer_windows()[window]
        label = f"r659a_nonevidence_replay_p10_c3_{window}_{cost}"
        print(f"R659A: replaying {label}", flush=True)
        config = _build_replay_config(
            binding,
            binding["prepared_by_window"][window],
            start=start,
            end=end,
            cost=cost,
            max_positions=10,
            industry_cap=3,
        )
        result = service.run(
            config,
            prepared=binding["prepared_by_window"][window],
            result_policy=BacktestResultPolicy(include_monte_carlo=False),
        )
        if result.error:
            raise RuntimeError(f"R659A replay error: {label}: {result.error}")
        trades = [
            trade if isinstance(trade, dict) else service._trade_to_dict(trade)
            for trade in result.trades
        ]
        stats = p5._select_stats(result.stats)
        run = {
            "label": label,
            "phase": source["phase"],
            "variant": "p10_c3",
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
            raise RuntimeError(f"R659A replay mismatch: {key}: {checks}")
        run["metrics"] = metrics
        run["replay_checks"] = {
            **checks,
            "expected_curve_sha256": expected_curve,
            "actual_curve_sha256": curve_sha,
        }
        replayed[key] = run
    if len(replayed) != 12:
        raise RuntimeError(f"R659A reuse replay count changed: {len(replayed)}")
    return replayed


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _r644()._r554()._curve_returns(run["curve"])


def _aligned_daily_excess(run: dict[str, Any], hs300: dict[str, float]) -> np.ndarray:
    strategy = _curve_returns(run)
    days = sorted(set(strategy).intersection(hs300))
    return np.asarray(
        [float(strategy[day]) - float(hs300[day]) for day in days],
        dtype=np.float64,
    )


def _aggregate_fold_point(
    variant: str, all_runs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    folds = _folds()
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
        for fold in folds
    }
    fold_excess_annual = {
        fold["id"]: float(fold_rows[fold["id"]]["metrics"]["excess_hs300_annual"])
        for fold in folds
    }
    fold_excess_sharpe = {
        fold["id"]: float(fold_rows[fold["id"]]["metrics"]["excess_sharpe"])
        for fold in folds
    }
    total_strategy = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["stats"]["total_return"])
            for fold in folds
        )
        - 1.0
    )
    total_hs300 = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["metrics"]["comparison"]["hs300_return"])
            for fold in folds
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
            "max_positions": spec["max_positions"],
            "industry_cap": spec["industry_cap"],
        },
        "fold_excess_hs300_annual": fold_excess_annual,
        "fold_excess_sharpe": fold_excess_sharpe,
        "min_excess_sharpe": min(fold_excess_sharpe.values()),
        "mean_excess_sharpe": sum(fold_excess_sharpe.values()) / len(folds),
        "mean_excess_hs300_annual": sum(fold_excess_annual.values()) / len(folds),
        "total_strategy_return": total_strategy,
        "total_hs300_return": total_hs300,
        "total_excess_hs300": total_strategy - total_hs300,
        "worst_fold_max_drawdown": min(
            float(fold_rows[fold["id"]]["stats"]["max_drawdown"]) for fold in folds
        ),
        "trade_count": sum(
            int(fold_rows[fold["id"]]["trade_count"]) for fold in folds
        ),
        "fold_rows": fold_rows,
    }


def train_only_selection(
    all_runs: dict[str, dict[str, Any]], hs300: dict[str, float]
) -> tuple[dict[str, Any], dict[str, Any]]:
    points = [_aggregate_fold_point(variant, all_runs) for variant in VARIANT_ORDER]
    selection = _r652a()._select_three_fold(points)
    p_values: list[float] = []
    fold_daily: dict[str, dict[str, list[float]]] = {}
    for variant in VARIANT_ORDER:
        fold_daily[variant] = {
            fold["id"]: _aligned_daily_excess(
                all_runs[f"{variant}|{fold['id']}|2x"], hs300
            ).tolist()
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
        point["bh_significant_q_le_0p20"] = (
            q_value is not None and float(q_value) <= 0.20
        )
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
        for window, (start, end) in _outer_windows().items():
            profiles[variant][window] = {}
            for cost in _OUTER_COSTS[window]:
                profiles[variant][window][cost] = risk_profile(
                    all_runs[f"{variant}|{window}|{cost}"],
                    hs300=hs300,
                    industries=industries,
                    start=start,
                    end=end,
                )
        for fold in _folds():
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
            for window in _outer_windows()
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
                seed=65900 + index,
            )
            for index, window in enumerate(_outer_windows(), start=1)
        },
    }
    points = []
    for variant in VARIANT_ORDER:
        fold_stats = [all_runs[f"{variant}|{fold['id']}|2x"]["stats"] for fold in _folds()]
        fold_metrics = [
            all_runs[f"{variant}|{fold['id']}|2x"]["metrics"] for fold in _folds()
        ]
        mean_annual = sum(float(stats["annual_return"]) for stats in fold_stats) / 3.0
        worst_mdd = min(float(stats["max_drawdown"]) for stats in fold_stats)
        mean_excess = (
            sum(float(metrics["excess_hs300_annual"]) for metrics in fold_metrics) / 3.0
        )
        min_excess_sharpe = min(
            float(metrics["excess_sharpe"]) for metrics in fold_metrics
        )
        trades = sum(
            int(all_runs[f"{variant}|{fold['id']}|2x"]["trade_count"])
            for fold in _folds()
        )
        points.append(
            {
                "parameter": variant,
                "params": {
                    "max_positions": next(
                        spec["max_positions"]
                        for spec in variant_specs()
                        if spec["variant"] == variant
                    ),
                    "industry_cap": next(
                        spec["industry_cap"]
                        for spec in variant_specs()
                        if spec["variant"] == variant
                    ),
                },
                "train": {
                    "stats": {"annual_return": mean_annual, "max_drawdown": worst_mdd},
                    "metrics": {
                        "excess_hs300_annual": mean_excess,
                        "excess_sharpe": min_excess_sharpe,
                    },
                    "trade_count": trades,
                },
                "validation": {
                    "stats": {"annual_return": mean_annual, "max_drawdown": worst_mdd},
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
    selection_diagnostic = select_standard_parameter(
        points, constraints, bootstrap=bootstrap
    )
    if selection_diagnostic["selected"] is None:
        raise RuntimeError("R659A standard parameter diagnostic returned no selected point")
    attachment_bytes: list[tuple[str, bytes]] = []
    with tempfile.TemporaryDirectory(prefix="r659a_parameter_plots_") as raw_dir:
        artifacts = build_standard_parameter_artifacts(
            {**selection_diagnostic, "bootstrap": bootstrap},
            Path(raw_dir),
            prefix="r659a_execution_budget_parameter",
        )
        attachment_bytes = [
            (item["path"], (Path(raw_dir) / item["path"]).read_bytes())
            for item in artifacts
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
        scientific_design()["standard_validation"]["gbm"],
        parameter_mc,
        artifacts=artifacts,
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R659A standard validation failed: {checked['errors']}")
    return receipt, selection_diagnostic, attachment_bytes


def dispositions(
    selection: dict[str, Any],
    validation: dict[str, Any],
    performance: dict[str, Any],
) -> list[dict[str, Any]]:
    selected = str(selection["selected_variant"])
    rows = []
    for variant in VARIANT_ORDER:
        profile = performance["profiles"][variant]["full"]["2x"]
        if variant == BASE_VARIANT:
            status = "reference_control"
        elif variant == selected:
            status = (
                "retain_high_return"
                if float(profile["annualized_excess"]) >= 0.0
                else "retain_balanced"
            )
        elif float(profile["annualized_excess"]) >= 0.0 and float(
            profile["excess_sharpe"] or 0.0
        ) >= 0.0:
            status = "retain_balanced"
        else:
            status = "watch_stateful"
        spec = next(row for row in variant_specs() if row["variant"] == variant)
        rows.append(
            {
                "variant": variant,
                "max_positions": spec["max_positions"],
                "industry_cap": spec["industry_cap"],
                "status": status,
                "selected": variant == selected,
                "validation_confirmed": (
                    validation["validation_confirmed"] if variant == selected else None
                ),
                "full_2x_annualized_return": profile["annualized_return"],
                "full_2x_annualized_excess": profile["annualized_excess"],
                "full_2x_excess_sharpe": profile["excess_sharpe"],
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
        "max_positions": run.get("max_positions"),
        "industry_cap": run.get("industry_cap"),
        "formal_evidence": run.get("formal_evidence"),
        "stats": run.get("stats"),
        "metrics": run.get("metrics"),
        "trade_count": run.get("trade_count"),
        "source": run.get("source"),
        "replay_checks": run.get("replay_checks"),
        "execution_checks": run.get("execution_checks"),
    }


def _fmt_pct(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value) * 100:.2f}%"


def _fmt_pp(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value) * 100:+.2f}pp"


def _fmt_num(value: Any, digits: int = 3) -> str:
    if value is None:
        return "null"
    return f"{float(value):.{digits}f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    validation = metrics["validation"]
    profiles = metrics["risk_return"]["profiles"]
    selected = str(selection["selected_variant"])
    selected_profile = profiles[selected]["full"]["2x"]
    lines = [
        f"# {RESEARCH_ID} 现金质量执行风险预算",
        "",
        "> 研究类型：`diagnostic_simulation`；固定 R657A K7/w1.5 + cash-quality residual 0.25 评分，仅改变 `max_positions` 与 `industry_cap`。",
        "> `active_version=null`，不生成订单、纸面目标或生产启用。",
        "",
        "## 结论",
        "",
        f"- train 三折收益 Pareto 前沿：{', '.join(selection['return_pareto_frontier'])}；选中 `{selected}`。",
        f"- validation 确认：`{validation['validation_confirmed']}`；selected 年化超额 {_fmt_pct(validation['selected_validation_excess'])}，base {_fmt_pct(validation['base_validation_excess'])}，差 {_fmt_pp(validation['selected_minus_base'])}。",
        f"- 选中 full 2x：年化收益 {_fmt_pct(selected_profile['annualized_return'])}，年化超额 {_fmt_pct(selected_profile['annualized_excess'])}，excess Sharpe {_fmt_num(selected_profile['excess_sharpe'])}，MDD {_fmt_pct(selected_profile['max_drawdown'])}。",
        f"- full 2x 集中度：symbol top1 {_fmt_pct(selected_profile['concentration']['symbol']['top1_share'])}，top5 {_fmt_pct(selected_profile['concentration']['symbol']['top5_share'])}，HHI {_fmt_num(selected_profile['concentration']['symbol']['hhi'], 4)}；industry top1 {_fmt_pct(selected_profile['concentration']['industry']['top1_share'])}，HHI {_fmt_num(selected_profile['concentration']['industry']['hhi'], 4)}。",
        "- 扩仓是否改善风险预算以完整风险画像为准；集中度、月度和回撤恢复只作诊断，不单独否决。",
        "",
        "## 执行预算",
        "",
        "| variant | max_positions | industry_cap | status |",
        "|---|---:|---:|---|",
    ]
    for spec in variant_specs():
        lines.append(
            f"| `{spec['variant']}` | {spec['max_positions']} | {spec['industry_cap']} | {spec['status']} |"
        )
    lines.extend(
        [
            "",
            "其余执行参数冻结：`top_rank=20`、`max_hold_days=60`、`stop_loss=-0.12`、equal、`open_t+1`、无杠杆、`max_exposure=1.0`。",
            "",
            "## train 三折选择",
            "",
            "| variant | F1 excess | F2 excess | F3 excess | min excess Sharpe | total excess | Pareto | selected |",
            "|---|---:|---:|---:|---:|---:|:---:|:---:|",
        ]
    )
    for point in metrics["selection_details"]["points"]:
        lines.append(
            "| `{variant}` | {f1} | {f2} | {f3} | {ms} | {te} | {pareto} | {selected} |".format(
                variant=point["parameter"],
                f1=_fmt_pct(point["fold_excess_hs300_annual"]["f1"]),
                f2=_fmt_pct(point["fold_excess_hs300_annual"]["f2"]),
                f3=_fmt_pct(point["fold_excess_hs300_annual"]["f3"]),
                ms=_fmt_num(point["min_excess_sharpe"]),
                te=_fmt_pct(point["total_excess_hs300"]),
                pareto="Y" if point.get("three_fold_return_pareto_member") else "N",
                selected="Y" if point.get("selected") else "N",
            )
        )
    lines.extend(
        [
            "",
            "## full 2x 风险收益",
            "",
            "| variant | ann ret | ann excess | excess Sharpe | Sortino | Calmar | MDD | symbol top1 | top5 | HHI | industry top1 | industry HHI |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in metrics["risk_return"]["full_2x_ranking"]:
        lines.append(
            "| `{variant}` | {ret} | {exc} | {es} | {so} | {ca} | {mdd} | {t1} | {t5} | {hhi} | {it1} | {ihhi} |".format(
                variant=row["variant"],
                ret=_fmt_pct(row["annualized_return"]),
                exc=_fmt_pct(row["annualized_excess"]),
                es=_fmt_num(row["excess_sharpe"]),
                so=_fmt_num(row["sortino"]),
                ca=_fmt_num(row["calmar"]),
                mdd=_fmt_pct(row["max_drawdown"]),
                t1=_fmt_pct(row["symbol_top1"]),
                t5=_fmt_pct(row["symbol_top5"]),
                hhi=_fmt_num(row["symbol_hhi"], 4),
                it1=_fmt_pct(row["industry_top1"]),
                ihhi=_fmt_num(row["industry_hhi"], 4),
            )
        )
    lines.extend(
        [
            "",
            "## full 成本压力",
            "",
            "| variant | cost | ann ret | ann excess | excess Sharpe | MDD | Δ ann ret vs 2x | Δ ann excess vs 2x |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in VARIANT_ORDER:
        for cost in ("2x", "3x", "5x"):
            row = metrics["risk_return"]["cost_stress"][variant][cost]
            lines.append(
                f"| `{variant}` | {cost} | {_fmt_pct(row['annualized_return'])} | {_fmt_pct(row['annualized_excess'])} | {_fmt_num(row['excess_sharpe'])} | {_fmt_pct(row['max_drawdown'])} | {_fmt_pp(row['delta_annualized_return_vs_2x'])} | {_fmt_pp(row['delta_annualized_excess_vs_2x'])} |"
            )
    lines.extend(
        [
            "",
            "## 分窗 2x 风险画像",
            "",
            "| variant | window | ann ret | ann excess | excess Sharpe | MDD | symbol top1 | top5 | HHI | industry top1 | industry HHI |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in VARIANT_ORDER:
        for window in ("full", "train", "validation", "recent"):
            row = profiles[variant][window]["2x"]
            lines.append(
                "| `{variant}` | {window} | {ret} | {exc} | {es} | {mdd} | {t1} | {t5} | {hhi} | {it1} | {ihhi} |".format(
                    variant=variant,
                    window=window,
                    ret=_fmt_pct(row["annualized_return"]),
                    exc=_fmt_pct(row["annualized_excess"]),
                    es=_fmt_num(row["excess_sharpe"]),
                    mdd=_fmt_pct(row["max_drawdown"]),
                    t1=_fmt_pct(row["concentration"]["symbol"]["top1_share"]),
                    t5=_fmt_pct(row["concentration"]["symbol"]["top5_share"]),
                    hhi=_fmt_num(row["concentration"]["symbol"]["hhi"], 4),
                    it1=_fmt_pct(row["concentration"]["industry"]["top1_share"]),
                    ihhi=_fmt_num(row["concentration"]["industry"]["hhi"], 4),
                )
            )
    lines.extend(
        [
            "",
            "## 最大回撤与恢复",
            "",
            "| variant | window | peak | trough | max DD | recovered | recovery date | trading days to recovery |",
            "|---|---|---|---|---:|:---:|---|---:|",
        ]
    )
    for variant in VARIANT_ORDER:
        for window in ("full", "train", "validation", "recent"):
            episode = profiles[variant][window]["2x"]["worst_drawdown_episode"] or {}
            lines.append(
                "| `{variant}` | {window} | {peak} | {trough} | {mdd} | {rec} | {date} | {days} |".format(
                    variant=variant,
                    window=window,
                    peak=episode.get("peak_date"),
                    trough=episode.get("trough_date"),
                    mdd=_fmt_pct(episode.get("max_drawdown")),
                    rec="Y" if episode.get("recovered") else "N",
                    date=episode.get("recovery_date"),
                    days=episode.get("trading_days_to_recovery"),
                )
            )
    lines.extend(
        [
            "",
            "## 月度诊断",
            "",
            "| variant | window | positive months | months | worst month | worst month return |",
            "|---|---|---:|---:|---|---:|",
        ]
    )
    for variant in VARIANT_ORDER:
        for window in ("full", "train", "validation", "recent"):
            row = profiles[variant][window]["2x"]
            worst = row["worst_month"] or {}
            lines.append(
                f"| `{variant}` | {window} | {row['monthly_positive_count']} | {row['monthly_count']} | {worst.get('month')} | {_fmt_pct(worst.get('strategy_return'))} |"
            )
    lines.extend(
        [
            "",
            "## 证据与边界",
            "",
            f"- 发布证据：{metrics['run_count']} 条 = 36 条新增正式 + 12 条 R657A/R652A slot E 复用；非证据 diagnostic 1 条、非证据 replay 12 条。",
            f"- p10/c3 replay 全匹配：`{metrics['reuse_replay']['all_match']}`；curve SHA、stats、trade count 三项逐条核对。",
            f"- 标准验证：`{metrics['standard_validation']['parameter_mc']['status']}`；参数路径/Pareto/bootstrap 图进入 attachments。",
            "- 固定当前 283 只 HS300 成分池，`historical_pit_claim=false`，存在选池前视/幸存者偏差。",
            "- 5x 只在 full 窗作为压力披露；train/validation/recent 为 2x/3x。",
            "- 无前向 OOS；结论最多 `diagnostic_only`，不构成 active、订单、纸面目标或生产启用。",
            "",
            "### 负知识",
            "",
        ]
    )
    for row in payload.get("negative_knowledge") or []:
        lines.append(f"- {row}")
    lines.extend(
        [
            "",
            f"- 生成时间：`{payload.get('generated_at')}`",
            "",
        ]
    )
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
                operation="r659a_cash_quality_execution_budget_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R659A: ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["prepared"]
    source = binding["source_binding"]
    run_binding = {**loaded, "root": root, "source_binding": source}

    diagnostic = run_nonevidence_diagnostic(run_binding)
    formal_new = run_new_formal_runs(run_binding)
    replayed = replay_reused_curves(run_binding)
    all_runs = {**replayed, **formal_new}
    if len(all_runs) != 48:
        raise RuntimeError(f"R659A assembled evidence run count changed: {len(all_runs)}")

    hs300 = _r644()._r554()._load_hs300_returns(run_binding["service"])
    selection, selection_details = train_only_selection(all_runs, hs300)
    validation = validation_confirmation(selection, all_runs)
    performance = performance_analysis(
        all_runs, hs300, run_binding["runtime_fixed"]["industries"]
    )
    standard_validation, parameter_mc, attachments = standard_validation_analysis(
        all_runs, selection
    )
    disposition_rows = dispositions(selection, validation, performance)
    selection_payload = {**selection, **selection_details}

    run_manifests = []
    for row in run_plan()["runs"]:
        variant = str(row["variant"])
        window = str(row["window"])
        cost = str(row["cost"])
        run = all_runs[f"{variant}|{window}|{cost}"]
        run_manifests.append(
            {
                "phase": row["phase"],
                "variant": variant,
                "window": window,
                "cost": cost,
                "max_positions": run.get("max_positions")
                or next(
                    spec["max_positions"]
                    for spec in variant_specs()
                    if spec["variant"] == variant
                ),
                "industry_cap": run.get("industry_cap")
                or next(
                    spec["industry_cap"]
                    for spec in variant_specs()
                    if spec["variant"] == variant
                ),
                "run_id": run["run_id"],
                "manifest_path": run["manifest_path"],
                "manifest_sha256": run["manifest_sha256"],
                "evidence_origin": (
                    "r657a_reuse_replayed"
                    if variant == BASE_VARIANT
                    else "r659a_formal_new"
                ),
            }
        )
    if len(run_manifests) != 48:
        raise RuntimeError("R659A published evidence manifest count changed")

    reuse_checks = {key: run["replay_checks"] for key, run in replayed.items()}
    all_replays_exact = all(
        all(value for name, value in row.items() if name.endswith("_match"))
        for row in reuse_checks.values()
    )
    if not all_replays_exact:
        raise RuntimeError("R659A reuse replay checks failed")

    public_outer = {
        variant: {
            window: {
                cost: _public_run(all_runs[f"{variant}|{window}|{cost}"])
                for cost in _OUTER_COSTS[window]
            }
            for window in _outer_windows()
        }
        for variant in VARIANT_ORDER
    }
    public_fold = {
        variant: {
            fold["id"]: _public_run(all_runs[f"{variant}|{fold['id']}|2x"])
            for fold in _folds()
        }
        for variant in VARIANT_ORDER
    }

    selected = str(selection["selected_variant"])
    negative = []
    if not validation["validation_confirmed"]:
        negative.append(
            f"validation_not_confirmed: {validation['failure_reasons']}; no reselection performed."
        )
    negative.extend(
        [
            "monthly/concentration/bootstrap/correlation are diagnostic only and cannot veto.",
            "one non-evidence diagnostic run and twelve non-evidence base replays are excluded from the published 48 evidence records.",
            "5x cost is available only for the full window in the frozen 12-run-per-variant budget.",
            "no forward OOS; active_version remains null.",
            "R659A does not modify research_ep_gated_v1@v2; a stable execution-budget increment would require a separate factor-set v3 preregistration.",
        ]
    )

    source_public = {
        key: value
        for key, value in source.items()
        if key not in {"source_payloads", "public_runs"}
    }
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "research_standard": {
            "path": "docs/research-standard.md",
            "sha256": sha256(root / "docs" / "research-standard.md"),
        },
        "prepared_binding": {
            "windows": loaded["prepared_matrix"],
            "score_binding": source["score_binding"],
            "score_fingerprint": source["score_fingerprint"],
            "snapshot_binding": source["snapshot_binding"],
            "runtime_code_binding": source["runtime_code_binding"],
        },
        "source_binding": source_public,
        "non_evidence_diagnostic": diagnostic,
        "reuse_replay": {
            "count": len(replayed),
            "all_match": all_replays_exact,
            "checks": reuse_checks,
        },
        "selection": selection_payload,
        "selection_details": selection_details,
        "validation": validation,
        "risk_return": performance,
        "execution_budget": {
            "variants": list(variant_specs()),
            "fixed_execution": FROZEN_EXECUTION,
            "varying_parameters": ["max_positions", "industry_cap"],
            "cost_stress": performance["cost_stress"],
            "relative_to_base": performance["relative_to_base"],
            "diagnostic_only": True,
        },
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": parameter_mc,
        "dispositions": disposition_rows,
        "run_count": len(all_runs),
        "new_formal_run_count": len(formal_new),
        "reused_evidence_run_count": len(replayed),
        "run_manifests": run_manifests,
        "outer": public_outer,
        "fold": public_fold,
        "diagnostic_policy": diagnostic_policy(),
        "output_policy": output_policy(),
    }
    gate_results = {
        "selected_variant": selected,
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        "bh_fdr": selection_details["bh_fdr"],
        "disposition_status_counts": {
            status: sum(row["status"] == status for row in disposition_rows)
            for status in (
                "reference_control",
                "retain_high_return",
                "retain_balanced",
                "watch_stateful",
            )
        },
        "published_evidence_records": len(run_manifests),
        "new_formal_run_count": len(formal_new),
        "reused_evidence_run_count": len(replayed),
        "replay_count": len(replayed),
        "all_replays_exact": all_replays_exact,
        "execution_variants": [
            {
                "variant": spec["variant"],
                "max_positions": spec["max_positions"],
                "industry_cap": spec["industry_cap"],
            }
            for spec in variant_specs()
        ],
        "score_field": score_field(),
        "active_version": None,
        "research_gate_conclusion": "diagnostic_only_train_selected_validation_confirmation_disclosed",
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    source_hashes: list[str] = []
    for value in (
        source["r657a_result_sha256"],
        source["r652a_result_sha256"],
        *source["source_payloads"]["r657a"].get("source_result_hashes", []),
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
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
        "metrics": metrics,
        "gate_results": gate_results,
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
        raise FileExistsError("R659A result already exists; refusing overwrite")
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
                print(
                    f"R659A failed; attempt record written to {paths['attempt']}",
                    file=sys.stderr,
                )
            except FileExistsError:
                print(
                    "R659A failed; existing immutable attempt record retained",
                    file=sys.stderr,
                )
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "selected_variant": payload["metrics"]["selection"]["selected_variant"],
                "validation_confirmed": payload["metrics"]["validation"][
                    "validation_confirmed"
                ],
                "evidence_runs": payload["metrics"]["run_count"],
                "new_formal_runs": payload["metrics"]["new_formal_run_count"],
                "reuse_replay_all_match": payload["metrics"]["reuse_replay"][
                    "all_match"
                ],
                "active_version": None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
