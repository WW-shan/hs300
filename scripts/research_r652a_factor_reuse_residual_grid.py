#!/usr/bin/env python3
"""R652A: 旧因子全量再利用：正向/反向、残差降权与组合增量诊断。

纯历史 ``diagnostic_simulation``。底座严格复用 R649C 选中的 R578 K7/w1.5：
n_active>=7 时 EP 权重 1.5，否则 EP=0；fallback 期 EP=0。12 个候选变体只在
底座上加入一个旧因子：7 个按 R632B 冻结方向/符号做核心残差降权，quality_value
额外按反向 direction=low 做原值 rank 与残差两种对照，log_amount 按 R634A
train_sign=-1 以 direction=low 残差使用。所有残差均为逐日横截面 OLS：
direction-adjusted rank(candidate) ~ intercept + beta * direction-adjusted core_score，
残差再逐日 rank percentile；不使用未来收益，不做 pooled OLS，不按 validation 重定向。

评价遵循 docs/research-standard.md §1.1：收益优先、风险需有补偿；月度、bootstrap、
time_concentrated 只披露不否决。14 gate 作为历史对照保留，另给出 R651 风格风险收益
排序与 incremental.portfolio_gate 默认容差诊断。所有 12 变体均给出处置。

冻结选择只用 train：先报告 train 全窗 2x 的“年化超额降序、excess Sharpe 降序、
Calmar 降序”排序；最终选择在三折收益 Pareto 前沿内按 max-min excess Sharpe，
平局按三折总超额、再按网格顺序。validation/recent/full 不参与选择。

流程：--design-check -> --freeze-preregistration -> --preflight -> run（含 publish）。
不联网、不采集、不定时、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import inspect
import json
import math
import os
import sys
import tempfile
import time
import traceback
from collections.abc import Mapping
from datetime import date, datetime
from functools import lru_cache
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
from app.factor_research.incremental import portfolio_gate  # noqa: E402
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
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.strategy.scoring import materialize_scoring_columns  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r652a_factor_reuse_residual_grid_preregistration.json"
)


@lru_cache(maxsize=None)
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


@lru_cache(maxsize=1)
def _r644() -> Any:
    return _load_module("research_r644_bk6_confirmation")


@lru_cache(maxsize=1)
def _r649c() -> Any:
    return _load_module("research_r649c_train_fold_stability_selection")


@lru_cache(maxsize=1)
def _r650a() -> Any:
    return _load_module("research_r650a_ep_dividend_orthogonalization")


@lru_cache(maxsize=1)
def _r632b() -> Any:
    return _load_module("research_r632b_untested_factor_screen")


@lru_cache(maxsize=1)
def _r634a() -> Any:
    return _load_module("research_r634a_core_orthogonality_screen")


@lru_cache(maxsize=1)
def _r651() -> Any:
    return _load_module("research_r651_ep_risk_reward_library")


def _paths() -> dict[str, Path]:
    root = _project_root()
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r652a_factor_reuse_residual_grid_result.json",
        "markdown": research / "r652a_factor_reuse_residual_grid_result.md",
        "attempt": research / "r652a_attempt1_failure.json",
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
        "r649c_prereg": research / "r649c_train_fold_stability_selection_preregistration.json",
        "r649c_result": research / "r649c_train_fold_stability_selection_result.json",
        "r649c_markdown": research / "r649c_train_fold_stability_selection_result.md",
        "r649c_runner": root / "scripts" / "research_r649c_train_fold_stability_selection.py",
        "r650a_prereg": research / "r650a_ep_dividend_orthogonalization_preregistration.json",
        "r650a_result": research / "r650a_ep_dividend_orthogonalization_result.json",
        "r650a_markdown": research / "r650a_ep_dividend_orthogonalization_result.md",
        "r650a_runner": root / "scripts" / "research_r650a_ep_dividend_orthogonalization.py",
        "r651_prereg": research / "r651_ep_risk_reward_library_preregistration.json",
        "r651_result": research / "r651_ep_risk_reward_library_result.json",
        "r651_markdown": research / "r651_ep_risk_reward_library_result.md",
        "r651_runner": root / "scripts" / "research_r651_ep_risk_reward_library.py",
        "catalog_manifest": root
        / "data"
        / "factor_research"
        / "catalog"
        / "library_manifest_2026-12-03_v2.json",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


@lru_cache(maxsize=1)
def _folds() -> tuple[dict[str, Any], ...]:
    return (
        {"id": "f1", "label": "F1", "start": date(2022, 5, 5), "end": date(2022, 12, 31), "order": 0},
        {"id": "f2", "label": "F2", "start": date(2023, 1, 1), "end": date(2023, 12, 31), "order": 1},
        {"id": "f3", "label": "F3", "start": date(2024, 1, 1), "end": date(2024, 12, 31), "order": 2},
    )


def _variant_grid() -> tuple[dict[str, Any], ...]:
    return (
        {
            "variant": "base_k7_w1p5",
            "slot": "base",
            "label": "EP K7/w1.5 底座",
            "factor_key": "ep",
            "factor_id": "uf_ep_roe_pb",
            "direction": "high",
            "mode": "base",
            "weight": 1.5,
            "residual": False,
        },
        {
            "variant": "low_amount_20_residual_w0p10",
            "slot": "A",
            "label": "uf_low_amount_20 high 残差 w0.10",
            "factor_key": "low_amount_20",
            "factor_id": "uf_low_amount_20",
            "direction": "high",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "low_amount_residual_w0p10",
            "slot": "B",
            "label": "uf_low_amount high 残差 w0.10",
            "factor_key": "low_amount",
            "factor_id": "uf_low_amount",
            "direction": "high",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "liquidity_structure_residual_w0p10",
            "slot": "C",
            "label": "cf_liquidity_structure sign=+1 残差 w0.10",
            "factor_key": "liquidity_structure",
            "factor_id": "cf_liquidity_structure",
            "direction": "high",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "cash_quality_residual_w0p10",
            "slot": "D",
            "label": "uf_cash_quality high 残差 w0.10",
            "factor_key": "cash_quality",
            "factor_id": "uf_cash_quality",
            "direction": "high",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "cash_quality_residual_w0p25",
            "slot": "E",
            "label": "uf_cash_quality high 残差 w0.25",
            "factor_key": "cash_quality",
            "factor_id": "uf_cash_quality",
            "direction": "high",
            "mode": "residual",
            "weight": 0.25,
            "residual": True,
        },
        {
            "variant": "cash_quality_residual_w0p50",
            "slot": "F",
            "label": "uf_cash_quality high 残差 w0.50",
            "factor_key": "cash_quality",
            "factor_id": "uf_cash_quality",
            "direction": "high",
            "mode": "residual",
            "weight": 0.50,
            "residual": True,
        },
        {
            "variant": "merton_dd_residual_w0p10",
            "slot": "G",
            "label": "uf_merton_dd high 残差 w0.10",
            "factor_key": "merton_dd",
            "factor_id": "uf_merton_dd",
            "direction": "high",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "short_term_risk_reversal_residual_w0p10",
            "slot": "H",
            "label": "cf_short_term_risk_reversal sign=+1 残差 w0.10",
            "factor_key": "short_term_risk_reversal",
            "factor_id": "cf_short_term_risk_reversal",
            "direction": "high",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "log_amount_low_residual_w0p10",
            "slot": "I",
            "label": "log_amount low 残差 w0.10",
            "factor_key": "log_amount",
            "factor_id": "log_amount",
            "direction": "low",
            "mode": "residual",
            "weight": 0.10,
            "residual": True,
        },
        {
            "variant": "log_amount_low_residual_w0p25",
            "slot": "J",
            "label": "log_amount low 残差 w0.25",
            "factor_key": "log_amount",
            "factor_id": "log_amount",
            "direction": "low",
            "mode": "residual",
            "weight": 0.25,
            "residual": True,
        },
        {
            "variant": "quality_value_defensive_low_raw_w0p25",
            "slot": "K",
            "label": "uf_quality_value_defensive 反向 low 原值 rank w0.25",
            "factor_key": "quality_value_defensive",
            "factor_id": "uf_quality_value_defensive",
            "direction": "low",
            "mode": "raw",
            "weight": 0.25,
            "residual": False,
        },
        {
            "variant": "quality_value_defensive_low_residual_w0p25",
            "slot": "L",
            "label": "uf_quality_value_defensive 反向 low 残差 w0.25",
            "factor_key": "quality_value_defensive",
            "factor_id": "uf_quality_value_defensive",
            "direction": "low",
            "mode": "residual",
            "weight": 0.25,
            "residual": True,
        },
    )


def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    candidate_variants = tuple(row["variant"] for row in grid if row["slot"] != "base")
    return {
        "research_id": "R652A",
        "runner": "scripts/research_r652a_factor_reuse_residual_grid.py",
        "standard_reference": "docs/research-standard.md#11-收益目标风险预算与因子再利用2026-12-09-起",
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
        "variants": variants,
        "candidate_variants": candidate_variants,
        "base_variant": "base_k7_w1p5",
        "score_fields": {
            row["variant"]: f"r652a_{row['variant']}_score" for row in grid
        },
        "factor_by_variant": {row["variant"]: row["factor_key"] for row in grid},
        "factor_id_by_variant": {row["variant"]: row["factor_id"] for row in grid},
        "direction_by_variant": {row["variant"]: row["direction"] for row in grid},
        "mode_by_variant": {row["variant"]: row["mode"] for row in grid},
        "weight_by_variant": {row["variant"]: row["weight"] for row in grid},
        "label_by_variant": {row["variant"]: row["label"] for row in grid},
        "slot_by_variant": {row["variant"]: row["slot"] for row in grid},
        "candidate_factor_ids": sorted({row["factor_id"] for row in grid if row["slot"] != "base"}),
        "factor_directions": {
            "uf_low_amount_20": "high",
            "uf_low_amount": "high",
            "cf_liquidity_structure": "high",
            "uf_cash_quality": "high",
            "uf_merton_dd": "high",
            "cf_short_term_risk_reversal": "high",
            "log_amount": "low",
            "uf_quality_value_defensive": "low",
        },
        "factor_orientation_source": {
            "uf_low_amount_20": "R632B declared_high",
            "uf_low_amount": "R632B declared_high",
            "cf_liquidity_structure": "R632B train_sign orientation_sign=+1",
            "uf_cash_quality": "R632B declared_high",
            "uf_merton_dd": "R632B declared_high",
            "cf_short_term_risk_reversal": "R632B train_sign orientation_sign=+1",
            "log_amount": "R634A train_sign orientation_sign=-1",
            "uf_quality_value_defensive": "R632B declared_high overridden to low per frozen R652A amendment",
        },
        "quality_value_override": {
            "factor_id": "uf_quality_value_defensive",
            "declared_direction": "high",
            "r632b_orientation_sign": 1,
            "r632b_train_ic": -0.013844,
            "r632b_full_ic": -0.008049,
            "evaluation_direction": "low",
            "reason": "用户冻结方向：负 IC 不删除，以 direction=low 表达反向 alpha；权重仍为非负暴露预算。",
        },
        "ep_factor_id": "uf_ep_roe_pb",
        "min_active_factors": 2,
        "support_threshold": 0.5,
        "ep_k": 7,
        "ep_w": 1.5,
        "residual_min_cross_section": 30,
        "residual_orthogonality_tolerance": 1e-8,
        "residual_mean_zero_tolerance": 1e-10,
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        "bootstrap_seeds": {
            "train_2x": 65201,
            "validation_2x": 65202,
            "recent_2x": 65203,
            "full_2x": 65204,
        },
        "portfolio_gate_tolerances": {
            "return_tolerance": 0.01,
            "sharpe_tolerance": 0.05,
            "drawdown_tolerance": 0.02,
        },
        "expected_outer_run_count": 117,
        "expected_fold_run_count": 36,
        "expected_total_run_count": 153,
        "r649c_base_variant": "conditional_state_ep_b_k7_w1p5",
        "r649c_base_score_field": "r645_conditional_state_ep_b_k7_w1p5_score",
        "base_structural_reference": "R649C selected_outer 9 runs and score_binding",
        "candidate_count": 12,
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


def _round_diagnostics(value: Any, digits: int = 12) -> Any:
    if isinstance(value, dict):
        return {key: _round_diagnostics(item, digits) for key, item in value.items()}
    if isinstance(value, list):
        return [_round_diagnostics(item, digits) for item in value]
    if isinstance(value, tuple):
        return tuple(_round_diagnostics(item, digits) for item in value)
    if isinstance(value, float):
        return round(value, digits)
    return value


def _run_matrix_document() -> list[dict[str, Any]]:
    c = _constants()
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                rows.append(
                    {
                        "phase": "outer",
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                    }
                )
    if len(rows) != c["expected_outer_run_count"]:
        raise RuntimeError(f"R652A outer run matrix must have 117 rows, got {len(rows)}")
    fold_rows = [
        {
            "phase": "train_fold",
            "variant": variant,
            "window": fold["id"],
            "cost": "2x",
        }
        for variant in c["candidate_variants"]
        for fold in _folds()
    ]
    if len(fold_rows) != c["expected_fold_run_count"]:
        raise RuntimeError(f"R652A fold run matrix must have 36 rows, got {len(fold_rows)}")
    return rows + fold_rows


@lru_cache(maxsize=1)
def _bind_r644() -> Any:
    """Bind R644 helper constants to R652A without changing R644 source bytes."""
    module = _r644()
    module._constants = _constants
    return module


def _directional_percentile_expr(column: str, direction: str) -> pl.Expr:
    return _r644()._r635()._directional_percentile_expr(column, direction)


def _residual_rank_percentile_expr(column: str) -> pl.Expr:
    """残差方向固定为 high；负向因子已在第一步 direction=low 中定向。"""
    return _directional_percentile_expr(column, "high").cast(pl.Float64)


def _residual_algorithm_document() -> dict[str, Any]:
    c = _constants()
    return {
        "name": "r652a_daily_rank_core_ols_residual",
        "version": 1,
        "step_1_rank": (
            "daily direction-adjusted percentile rank: (rank_average - 1) / "
            "max(n_non_null - 1, 1), clipped [0,1]; candidate direction is the frozen "
            "R632B orientation_sign/declared direction, except quality_value_defensive "
            "is explicitly direction=low in this preregistration; MIN_CROSS_SECTION=30"
        ),
        "step_1_core": (
            "core_score is the R578 static 13-factor direction-adjusted equal-weight "
            "percentile composite on the 0..100 scale; it is already direction-adjusted "
            "and is used directly as the OLS regressor"
        ),
        "step_2_ols": (
            "per date, OLS candidate_rank = intercept + beta * (core_score / 100) + residual; "
            f"minimum paired cross-section = {c['residual_min_cross_section']}; "
            "core_score is scaled by 1/100 only to keep beta in a readable unit"
        ),
        "step_3_residual_rank": (
            "residual is converted with the same daily percentile rank formula, direction high"
        ),
        "forbidden": [
            "no forward return in residualization",
            "no pooled/time-series OLS",
            "no train_sign re-orientation after observing returns",
            "no validation/recent sign flip",
            "no industry or size neutralization in this round",
        ],
        "missing_null_semantics": (
            "candidate value null -> candidate rank null and candidate term skipped from "
            "both numerator and denominator; residual requires candidate rank and core_score "
            "paired non-null with >=30 observations; core rank null is skipped; all-null "
            "composite row stays null"
        ),
    }


def _residual_algorithm_source() -> str:
    return "\n".join(
        [
            json.dumps(
                _residual_algorithm_document(),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            inspect.getsource(_residual_rank_percentile_expr),
            inspect.getsource(_residualize_rank_against_core),
        ]
    )


def residual_algorithm_code_sha256() -> str:
    return hashlib.sha256(_residual_algorithm_source().encode("utf-8")).hexdigest()


def _daily_corr_summary(frame: pl.DataFrame, left: str, right: str) -> dict[str, Any]:
    c = _constants()
    selected = frame.select(
        "date",
        pl.col(left).cast(pl.Float64).alias("_left"),
        pl.col(right).cast(pl.Float64).alias("_right"),
    ).filter(
        pl.col("_left").is_not_null()
        & pl.col("_right").is_not_null()
        & pl.col("_left").is_finite()
        & pl.col("_right").is_finite()
    )
    daily = (
        selected.group_by("date")
        .agg(pl.len().alias("n"), pl.corr("_left", "_right").alias("correlation"))
        .filter(
            (pl.col("n") >= c["residual_min_cross_section"])
            & pl.col("correlation").is_finite()
        )
    )
    pooled = (
        float(selected.select(pl.corr("_left", "_right")).item())
        if selected.height >= c["residual_min_cross_section"]
        else None
    )
    return {
        "method": "pearson_of_directional_daily_ranks_or_residual",
        "minimum_paired_cross_section": c["residual_min_cross_section"],
        "n_paired_rows": int(selected.height),
        "n_dates": int(daily.height),
        "mean": float(daily["correlation"].mean()) if daily.height else None,
        "min": float(daily["correlation"].min()) if daily.height else None,
        "max": float(daily["correlation"].max()) if daily.height else None,
        "mean_abs": float(daily["correlation"].abs().mean()) if daily.height else None,
        "max_abs": float(daily["correlation"].abs().max()) if daily.height else None,
        "pooled": pooled,
    }


def _corr_by_window(frame: pl.DataFrame, left: str, right: str) -> dict[str, Any]:
    c = _constants()
    return {
        window: _daily_corr_summary(
            frame.filter((pl.col("date") >= start) & (pl.col("date") <= end)),
            left,
            right,
        )
        for window, (start, end) in c["windows"].items()
    }


def _residualize_rank_against_core(
    rank_frame: pl.DataFrame,
    rank_column: str,
    raw_output: str,
    rank_output: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """逐日 rank -> 对 core_score OLS 残差 -> 逐日 rank；只用同日横截面。"""
    c = _constants()
    candidate = pl.col(rank_column)
    core = pl.col("core_score") / 100.0
    paired = rank_frame.select(
        "date", candidate.alias("_candidate"), core.alias("_core")
    ).filter(
        pl.col("_candidate").is_not_null()
        & pl.col("_core").is_not_null()
        & pl.col("_candidate").is_finite()
        & pl.col("_core").is_finite()
    )
    ols = (
        paired.group_by("date")
        .agg(
            pl.len().alias("_ols_n"),
            pl.mean("_candidate").alias("_ols_mean_candidate"),
            pl.mean("_core").alias("_ols_mean_core"),
            pl.cov("_candidate", "_core").alias("_ols_cov"),
            pl.var("_core").alias("_ols_var_core"),
            pl.corr("_candidate", "_core").alias("_ols_corr"),
        )
        .filter(pl.col("_ols_n") >= c["residual_min_cross_section"])
        .with_columns(
            pl.when(pl.col("_ols_var_core") > 0.0)
            .then(pl.col("_ols_cov") / pl.col("_ols_var_core"))
            .otherwise(None)
            .alias("_ols_beta")
        )
        .with_columns(
            (
                pl.col("_ols_mean_candidate")
                - pl.col("_ols_beta") * pl.col("_ols_mean_core")
            ).alias("_ols_intercept"),
            (pl.col("_ols_corr") ** 2).alias("_ols_r2"),
        )
    )
    rank_frame = rank_frame.join(
        ols.select(
            "date",
            "_ols_n",
            "_ols_beta",
            "_ols_intercept",
            "_ols_r2",
            "_ols_corr",
        ),
        on="date",
        how="left",
    )
    rank_frame = rank_frame.with_columns(
        pl.when(
            (pl.col("_ols_n") >= c["residual_min_cross_section"])
            & pl.col("_ols_beta").is_finite()
            & pl.col("_ols_intercept").is_finite()
            & candidate.is_not_null()
            & (pl.col("core_score") / 100.0).is_finite()
        )
        .then(
            candidate
            - pl.col("_ols_intercept")
            - pl.col("_ols_beta") * (pl.col("core_score") / 100.0)
        )
        .otherwise(None)
        .alias(raw_output)
    )
    rank_frame = rank_frame.with_columns(
        _residual_rank_percentile_expr(raw_output).alias(rank_output)
    )
    residual_stats = (
        rank_frame.select("date", raw_output)
        .filter(pl.col(raw_output).is_not_null())
        .group_by("date")
        .agg(
            pl.len().alias("_residual_n"),
            pl.mean(raw_output).alias("_residual_mean"),
            pl.std(raw_output).alias("_residual_std"),
        )
    )
    rank_frame = rank_frame.join(residual_stats, on="date", how="left")

    def summary(window: str) -> dict[str, Any]:
        start, end = c["windows"][window]
        rows = ols.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        resid_rows = residual_stats.filter(
            (pl.col("date") >= start) & (pl.col("date") <= end)
        )
        if rows.height == 0:
            return {"n_dates": 0}
        return {
            "n_dates": int(rows.height),
            "minimum_cross_section": int(rows["_ols_n"].min()),
            "maximum_cross_section": int(rows["_ols_n"].max()),
            "mean_beta": float(rows["_ols_beta"].mean()),
            "mean_intercept": float(rows["_ols_intercept"].mean()),
            "mean_r2": float(rows["_ols_r2"].mean()),
            "median_r2": float(rows["_ols_r2"].median()),
            "residual_std_mean": float(resid_rows["_residual_std"].mean()),
            "residual_mean_abs_max": float(resid_rows["_residual_mean"].abs().max()),
        }

    orthogonality = _corr_by_window(rank_frame, raw_output, "core_score")
    diagnostics = {
        "rank_column": rank_column,
        "raw_output": raw_output,
        "rank_output": rank_output,
        "ols_by_window": {window: summary(window) for window in c["windows"]},
        "residual_raw_vs_core_score": orthogonality,
        "residual_rank_vs_core_score": _corr_by_window(
            rank_frame, rank_output, "core_score"
        ),
        "candidate_rank_vs_core_score": _corr_by_window(
            rank_frame, rank_column, "core_score"
        ),
        "checks": {
            "raw_residual_orthogonal_to_core": {
                window: (
                    item["max_abs"] is not None
                    and item["max_abs"] <= c["residual_orthogonality_tolerance"]
                )
                for window, item in orthogonality.items()
            },
            "raw_residual_daily_mean_zero": {
                window: (
                    summary(window).get("residual_mean_abs_max") is not None
                    and summary(window)["residual_mean_abs_max"]
                    <= c["residual_mean_zero_tolerance"]
                )
                for window in c["windows"]
            },
        },
    }
    rank_frame = rank_frame.drop(
        [
            "_ols_n",
            "_ols_beta",
            "_ols_intercept",
            "_ols_r2",
            "_ols_corr",
            "_residual_n",
            "_residual_mean",
            "_residual_std",
        ]
    )
    return rank_frame, diagnostics


def _source_binding() -> dict[str, Any]:
    p = _paths()
    groups = {
        "r630": (p["r630_prereg"], p["r630_result"], p["r630_markdown"], p["r630_runner"]),
        "r632b": (p["r632b_prereg"], p["r632b_result"], p["r632b_markdown"], p["r632b_runner"]),
        "r634a": (p["r634a_prereg"], p["r634a_result"], p["r634a_markdown"], p["r634a_runner"]),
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


def _candidate_binding() -> dict[str, Any]:
    c = _constants()
    r632 = _r632b()
    r632._ensure_runtime_registry()
    bundle, definition_hash = r632.factor_definition_bundle()
    specs = r632.candidate_specs()
    r632_result = json.loads(_paths()["r632b_result"].read_text(encoding="utf-8"))
    r634a_result = json.loads(_paths()["r634a_result"].read_text(encoding="utf-8"))

    rows: dict[str, Any] = {}
    for factor_id in c["candidate_factor_ids"]:
        if factor_id == "log_amount":
            row = r634a_result["metrics"]["factors"].get("log_amount")
            if row is None:
                raise RuntimeError("R634A result missing log_amount")
            direction = c["factor_directions"][factor_id]
            orientation = int(row.get("orientation_sign") or 0)
            if orientation != -1 or direction != "low":
                raise RuntimeError("log_amount frozen orientation changed")
            rows[factor_id] = {
                "factor_id": factor_id,
                "label": row.get("label"),
                "kind": row.get("kind"),
                "declared_direction": row.get("declared_direction"),
                "frozen_orientation_sign": orientation,
                "frozen_orientation_source": row.get("orientation_source"),
                "evaluation_direction": direction,
                "definition_fingerprint": row.get("definition_fingerprint"),
                "custom_file": None,
                "custom_file_sha256": None,
                "formula_text": row.get("formula_text"),
                "r632b_train_ic": None,
                "r632b_validation_ic": None,
                "r632b_recent_ic": None,
                "r632b_full_ic": None,
                "r634a_train_ic": row.get("train_ic"),
                "r634a_validation_ic": row.get("validation_ic"),
                "r634a_recent_ic": row.get("recent_ic"),
                "r634a_full_ic": row.get("full_ic"),
                "tier": row.get("tier"),
                "source": "R634A",
            }
            if not rows[factor_id]["definition_fingerprint"]:
                raise RuntimeError("log_amount definition fingerprint missing")
            continue

        spec = specs.get(factor_id)
        row = (r632_result.get("metrics", {}).get("factors") or {}).get(factor_id)
        if spec is None or row is None:
            raise RuntimeError(f"R632B candidate missing: {factor_id}")
        orientation = int(row.get("orientation_sign") or 0)
        if orientation not in {-1, 1}:
            raise RuntimeError(f"candidate orientation invalid: {factor_id}")
        declared = row.get("declared_direction")
        frozen_direction = "high" if orientation == 1 else "low"
        configured_direction = c["factor_directions"][factor_id]
        if factor_id == "uf_quality_value_defensive":
            if declared != "high" or orientation != 1 or configured_direction != "low":
                raise RuntimeError("quality_value_defensive frozen override changed")
            evaluation_direction = "low"
        else:
            if configured_direction != frozen_direction:
                raise RuntimeError(
                    f"candidate direction differs from R632B sign: {factor_id} "
                    f"{configured_direction} != {frozen_direction}"
                )
            if declared in {"high", "low"} and declared != frozen_direction:
                raise RuntimeError(f"candidate declared direction mismatch: {factor_id}")
            evaluation_direction = frozen_direction
        custom_file = spec.get("custom_file")
        custom_hash = spec.get("custom_file_sha256")
        if custom_file:
            custom_path = _project_root() / custom_file
            if not custom_path.is_file() or sha256(custom_path) != custom_hash:
                raise RuntimeError(f"candidate custom definition changed: {factor_id}")
        rows[factor_id] = {
            "factor_id": factor_id,
            "label": row.get("label"),
            "kind": row.get("kind"),
            "declared_direction": declared,
            "frozen_orientation_sign": orientation,
            "frozen_orientation_source": row.get("orientation_source"),
            "evaluation_direction": evaluation_direction,
            "definition_fingerprint": spec.get("definition_fingerprint"),
            "custom_file": custom_file,
            "custom_file_sha256": custom_hash,
            "formula_text": row.get("formula_text"),
            "r632b_train_ic": row.get("train_ic"),
            "r632b_validation_ic": row.get("validation_ic"),
            "r632b_recent_ic": row.get("recent_ic"),
            "r632b_full_ic": row.get("full_ic"),
            "tier": row.get("tier"),
            "source": "R632B",
        }
        if not rows[factor_id]["definition_fingerprint"]:
            raise RuntimeError(f"candidate definition fingerprint missing: {factor_id}")

    return {
        "factor_definition_bundle_sha256": definition_hash,
        "r632b_factor_definition_bundle_sha256": definition_hash,
        "catalog_snapshot_id": bundle.get("catalog_snapshot_id"),
        "catalog_snapshot_path": bundle.get("catalog_snapshot_path"),
        "catalog_snapshot_sha256": bundle.get("catalog_snapshot_sha256"),
        "factors": rows,
        "quality_value_override": c["quality_value_override"],
    }


def _ep_weight_expr(fallback: pl.Expr, n_active: pl.Expr) -> pl.Expr:
    c = _constants()
    return (
        pl.when(fallback)
        .then(0.0)
        .otherwise(
            pl.when(n_active >= float(c["ep_k"]))
            .then(float(c["ep_w"]))
            .otherwise(0.0)
        )
    )


def _score_expr(
    *,
    numerator: pl.Expr,
    denominator: pl.Expr,
    ep_weight: pl.Expr,
    ep_rank: pl.Expr,
    candidate_weight: float,
    candidate_rank: pl.Expr | None,
) -> pl.Expr:
    ep_non_null = ep_rank.is_not_null()
    num = numerator + pl.when(ep_non_null).then(ep_weight * ep_rank).otherwise(0.0)
    den = denominator + pl.when(ep_non_null).then(ep_weight).otherwise(0.0)
    if candidate_rank is not None and candidate_weight != 0.0:
        candidate_non_null = candidate_rank.is_not_null()
        num = num + pl.when(candidate_non_null).then(
            pl.lit(float(candidate_weight)) * candidate_rank
        ).otherwise(0.0)
        den = den + pl.when(candidate_non_null).then(pl.lit(float(candidate_weight))).otherwise(0.0)
    return (
        pl.when(den > 0.0)
        .then(num / den * 100.0)
        .otherwise(pl.lit(float("nan")))
    )


def _conditional_panel(
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
    universe: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """物化 13 核心 rank、EP 底座与 12 个单因子增量 score。"""
    c = _constants()
    r644 = _r644()
    r578 = r644._r578()
    r635 = r644._r635()
    rank_frame, core_diag = r635._core_rank_frame(panel, candidate_panel)
    expected = panel.select("symbol", "date").sort(["date", "symbol"])
    if not rank_frame.select("symbol", "date").sort(["date", "symbol"]).equals(expected):
        raise RuntimeError("core rank frame symbol/date axis mismatch")
    rank_frame = rank_frame.join(
        panel.select("symbol", "date", "core_score", "score", "active_factor_count"),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("core_score join changed panel row count")

    r632 = _r632b()
    r632._ensure_runtime_registry()
    work_factor_ids = [
        fid for fid in c["candidate_factor_ids"] if fid != "log_amount"
    ]
    work_factor_ids = ["uf_ep_roe_pb", *work_factor_ids]
    work, work_evidence = r632.build_work_panel(
        list(universe["selected_symbols"]), cutoff=c["end"]
    )
    work_evidence = {key: value for key, value in work_evidence.items() if key != "build_seconds"}
    work_keys = work.select("symbol", "date").unique()
    if work_keys.height != work.height:
        raise RuntimeError("R632B work panel has duplicate symbol/date rows")
    missing = sorted(set(work_factor_ids) - set(work.columns))
    if missing:
        raise RuntimeError(f"R632B work panel missing factors: {missing}")
    rank_frame = rank_frame.join(
        work.select(["symbol", "date", *work_factor_ids]),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("R632B factor join changed panel row count")

    log_frame = materialize_scoring_columns(
        candidate_panel.select(["symbol", "date", "amount"]),
        ["log_amount"],
    ).sort(["symbol", "date"])
    rank_frame = rank_frame.join(
        log_frame.select(["symbol", "date", "log_amount"]),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("log_amount join changed panel row count")

    rank_columns: dict[str, str] = {}
    for factor_id in sorted({c["ep_factor_id"], *c["candidate_factor_ids"]}):
        direction = c["factor_directions"].get(factor_id, "high")
        raw_column = f"_r652a_rank_{factor_id}_raw"
        rank_frame = rank_frame.with_columns(
            _directional_percentile_expr(factor_id, direction)
            .cast(pl.Float64)
            .alias(raw_column)
        )
        rank_columns[factor_id] = raw_column

    residual_factor_ids = sorted(
        {
            c["factor_by_variant"][variant]
            for variant in c["candidate_variants"]
            if c["mode_by_variant"][variant] == "residual"
        }
    )
    residual_diagnostics: dict[str, Any] = {}
    residual_rank_columns: dict[str, str] = {}
    for factor_key in residual_factor_ids:
        factor_id = next(
            row["factor_id"] for row in c["grid"] if row["factor_key"] == factor_key
        )
        raw_rank = rank_columns[factor_id]
        raw_output = f"_r652a_residual_raw_{factor_id}"
        rank_output = f"_r652a_rank_{factor_id}_residual"
        rank_frame, diagnostics = _residualize_rank_against_core(
            rank_frame,
            raw_rank,
            raw_output,
            rank_output,
        )
        residual_rank_columns[factor_key] = rank_output
        residual_diagnostics[factor_key] = diagnostics

    pairs = r578.load_confirmed_pairs(_paths()["root"])
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = r578.confirmed_pair_hash(pairs)
    macro_frame = r578._load_macro_frame(_paths()["root"])
    state_frames = []
    for macro_id in sorted({str(row["macro_id"]) for row in pairs}):
        state = r644._r576().state_frame(
            macro_frame,
            macro_id,
            start=c["start"],
            train_end=c["train_end"],
        )
        state_frames.append(
            state.select("date", pl.col("_high").alias(f"_state_{macro_id}"))
        )
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    rank_frame = rank_frame.join(states, on="date", how="left").sort(["date", "symbol"])

    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    pair_by_factor: dict[str, list[dict[str, Any]]] = {
        factor_id: [] for factor_id in factor_ids
    }
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"core factor has no confirmed pairs: {factor_id}")
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = (
                state == 1
                if pair["direction"] == "high_state_better"
                else state == 0
            )
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        support = pl.sum_horizontal(
            [vote.fill_null(0.0) for vote in votes]
        ) / float(len(factor_pairs))
        rank_frame = rank_frame.with_columns(
            support.alias(f"_support_{factor_id}"),
            (support >= c["support_threshold"]).cast(pl.Int8).alias(
                f"_active_{factor_id}"
            ),
        )

    rank_frame = rank_frame.with_columns(
        pl.sum_horizontal(
            [pl.col(f"_active_{factor_id}") for factor_id in factor_ids]
        ).alias("_n_active")
    )
    fallback = pl.col("_n_active") < c["min_active_factors"]
    for factor_id in factor_ids:
        rank_frame = rank_frame.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )

    core_cols = [f"_r635_core_rank_{factor_id}" for factor_id in factor_ids]
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(column).is_not_null()
            )
            .then(pl.col(column))
            .otherwise(0.0)
            for factor_id, column in zip(factor_ids, core_cols, strict=True)
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(column).is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id, column in zip(factor_ids, core_cols, strict=True)
        ]
    )
    rank_frame = rank_frame.with_columns(
        (numerator / denominator * 100.0).alias("_r652a_r578_score_recomputed")
    )
    comparison = rank_frame.select(
        "symbol", "date", "_r652a_r578_score_recomputed"
    ).join(
        panel.select("symbol", "date", "score"),
        on=["symbol", "date"],
        how="full",
        coalesce=True,
    )
    score_null_mismatch = comparison.filter(
        (pl.col("_r652a_r578_score_recomputed").is_null() | pl.col("_r652a_r578_score_recomputed").is_nan())
        != (pl.col("score").is_null() | pl.col("score").is_nan())
    ).height
    score_max_abs_diff = float(
        comparison.select(
            (pl.col("_r652a_r578_score_recomputed").fill_nan(None) - pl.col("score").fill_nan(None)).abs().max()
        ).item()
        or 0.0
    )
    if score_null_mismatch or score_max_abs_diff > 1e-9:
        raise RuntimeError(
            "R578 conditional score reconstruction mismatch: "
            f"null={score_null_mismatch}, max_abs={score_max_abs_diff}"
        )

    n_active_f = pl.col("_n_active").cast(pl.Float64)
    ep_weight = _ep_weight_expr(fallback, n_active_f)
    ep_rank = pl.col(rank_columns[c["ep_factor_id"]])
    fields: dict[str, str] = {}
    for variant in c["variants"]:
        score_field = c["score_fields"][variant]
        fields[variant] = score_field
        if variant == c["base_variant"]:
            candidate_rank = None
            candidate_weight = 0.0
        else:
            factor_key = c["factor_by_variant"][variant]
            factor_id = c["factor_id_by_variant"][variant]
            mode = c["mode_by_variant"][variant]
            if mode == "raw":
                candidate_rank = pl.col(rank_columns[factor_id])
            elif mode == "residual":
                candidate_rank = pl.col(residual_rank_columns[factor_key])
            else:
                raise RuntimeError(f"unknown candidate mode: {mode}")
            candidate_weight = float(c["weight_by_variant"][variant])
        expression = _score_expr(
            numerator=numerator,
            denominator=denominator,
            ep_weight=ep_weight,
            ep_rank=ep_rank,
            candidate_weight=candidate_weight,
            candidate_rank=candidate_rank,
        )
        rank_frame = rank_frame.with_columns(
            ep_weight.alias("_ep_weight"),
            expression.alias(score_field),
        )

    base_field = c["score_fields"][c["base_variant"]]
    exit_rows = rank_frame.filter(pl.col("_n_active") < c["ep_k"])
    exit_comparison = exit_rows.select("symbol", "date", base_field).join(
        panel.select("symbol", "date", "score"),
        on=["symbol", "date"],
        how="inner",
    )
    if exit_comparison.height != exit_rows.height:
        raise RuntimeError(
            "R652A base contraction join row count "
            f"{exit_comparison.height} != {exit_rows.height}"
        )
    exit_null_mismatch = exit_comparison.filter(
        (pl.col(base_field).is_null() | pl.col(base_field).is_nan())
        != (pl.col("score").is_null() | pl.col("score").is_nan())
    ).height
    exit_ours_null_only = exit_comparison.filter(
        (pl.col(base_field).is_null() | pl.col(base_field).is_nan()) & pl.col("score").is_not_null() & pl.col("score").is_not_nan()
    ).height
    exit_r630_null_only = exit_comparison.filter(
        pl.col(base_field).is_not_null() & pl.col(base_field).is_not_nan() & (pl.col("score").is_null() | pl.col("score").is_nan())
    ).height
    exit_max_abs = float(
        exit_comparison.select((pl.col(base_field).fill_nan(None) - pl.col("score").fill_nan(None)).abs().max()).item()
        or 0.0
    )
    if exit_null_mismatch or exit_max_abs > 1e-9:
        sample = exit_comparison.filter(
            (pl.col(base_field).is_null() | pl.col(base_field).is_nan())
            != (pl.col("score").is_null() | pl.col("score").is_nan())
        ).head(5).to_dicts()
        raise RuntimeError(
            "R652A base K7 contraction score differs from R630 conditional: "
            f"null={exit_null_mismatch}, ours_null_only={exit_ours_null_only}, "
            f"r630_null_only={exit_r630_null_only}, max_abs={exit_max_abs}, sample={sample}"
        )

    core_sum_all = pl.sum_horizontal([pl.col(column) for column in core_cols])
    core_count_all = pl.sum_horizontal(
        [pl.col(column).is_not_null().cast(pl.Float64) for column in core_cols]
    )
    fallback_rows = rank_frame.filter(fallback)
    fallback_formula = core_sum_all / core_count_all * 100.0
    fallback_comparison = fallback_rows.select(
        "symbol", "date", base_field, fallback_formula.alias("_pure_core")
    )
    fallback_max_abs = float(
        fallback_comparison.select(
            (pl.col(base_field) - pl.col("_pure_core")).abs().max()
        ).item()
        or 0.0
    )
    if fallback_max_abs > 1e-9:
        raise RuntimeError(f"R652A base fallback score differs from pure core: {fallback_max_abs}")

    out = rank_frame.select(
        "symbol",
        "date",
        "_n_active",
        fallback.alias("_fallback"),
        "_ep_weight",
        "core_score",
        "score",
        "active_factor_count",
        *[rank_columns[factor_id] for factor_id in sorted(rank_columns)],
        *[residual_rank_columns[key] for key in sorted(residual_rank_columns)],
        *[fields[variant] for variant in c["variants"]],
    ).sort(["date", "symbol"])
    if out.height != panel.height:
        raise RuntimeError("conditional panel row count mismatch")

    def coverage(column: str, start: date, end: date) -> dict[str, Any]:
        rows = out.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        non_null = int((rows[column].is_not_null() & rows[column].is_not_nan()).sum())
        return {
            "rows": int(rows.height),
            "non_null": non_null,
            "non_null_ratio": round(non_null / rows.height, 10) if rows.height else None,
            "min": float(rows[column].min()) if non_null else None,
            "max": float(rows[column].max()) if non_null else None,
        }

    fallback_by_window: dict[str, Any] = {}
    active_distribution: dict[str, Any] = {}
    variant_coverage: dict[str, Any] = {}
    factor_coverage: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        rows = out.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        active_distribution[window] = [
            {"n_active": int(row["_n_active"]), "rows": int(row["len"])}
            for row in rows.group_by("_n_active").len().sort("_n_active").to_dicts()
        ]
        count = int(rows["_fallback"].sum())
        fallback_by_window[window] = {
            "rows": int(rows.height),
            "fallback_rows": count,
            "fallback_share": round(count / rows.height, 10) if rows.height else None,
            "min_active_factor": int(rows["_n_active"].min()) if rows.height else None,
            "max_active_factor": int(rows["_n_active"].max()) if rows.height else None,
        }
        variant_coverage[window] = {
            variant: coverage(field, start, end) for variant, field in fields.items()
        }
        factor_coverage[window] = {
            factor_id: coverage(column, start, end)
            for factor_id, column in sorted(rank_columns.items())
        }

    diagnostics = {
        "core_reconstruction": core_diag,
        "r578_score_reconstruction": {
            "rows": int(comparison.height),
            "null_mismatch_rows": int(score_null_mismatch),
            "max_abs_difference_vs_r630_score": score_max_abs_diff,
            "exact_float_equal": score_max_abs_diff == 0.0,
        },
        "base_k7_contraction_vs_r630_conditional": {
            "rows": int(exit_comparison.height),
            "null_mismatch_rows": int(exit_null_mismatch),
            "max_abs_difference_vs_r630_score": exit_max_abs,
            "exact_float_equal": bool(exit_null_mismatch == 0 and exit_max_abs == 0.0),
        },
        "base_fallback_equivalence": {
            "rows": int(fallback_comparison.height),
            "max_abs_difference_vs_pure_core": fallback_max_abs,
            "exact_float_equal": fallback_max_abs == 0.0,
        },
        "active_distribution": active_distribution,
        "fallback_by_window": fallback_by_window,
        "variant_score_coverage": variant_coverage,
        "factor_rank_coverage": factor_coverage,
        "residual_diagnostics": residual_diagnostics,
        "confirmed_pairs_sha256": pair_hash,
        "r632b_work_panel_evidence": work_evidence,
        "gate_semantics": {
            "pair_table": "R577A/R578 73 confirmed pairs frozen; not retrained",
            "support": "sum(binary pair votes with null macro state=0) / n_pairs_of_factor",
            "support_threshold": c["support_threshold"],
            "min_active_factors": c["min_active_factors"],
            "ep_gate": "n_active>=7 -> EP weight 1.5; otherwise EP=0; fallback EP=0",
            "candidate_addition": (
                "each candidate has one nonnegative exposure weight (0.10/0.25/0.50) "
                "applied whenever its rank is non-null; candidate does not vote in pair gate"
            ),
            "active_composite": (
                "(sum(active core ranks) + w_ep*ep_rank + w_c*candidate_rank) / "
                "(n_active + w_ep*non_null_ep + w_c*non_null_candidate)"
            ),
            "fallback_composite_base": "pure 13-core equal weight because EP=0 and no candidate",
            "null_semantics": (
                "candidate rank null skipped in numerator and denominator; EP rank null "
                "skipped; core rank null skipped; all-null row stays null"
            ),
        },
    }
    return out, _round_diagnostics(diagnostics)


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    return _r644()._r630()._prepared_preview(prepared)


def _score_binding_for_prepared(prepared: Any, fields: tuple[str, ...]) -> dict[str, str]:
    r630 = _r644()._r630()
    out: dict[str, str] = {}
    for field in fields:
        if field not in prepared.market_data.fields:
            raise RuntimeError(f"prepared matrix missing score field: {field}")
        out[field] = r630.array_digest(prepared.market_data.fields[field])
    return out


def _snapshot_binding(
    root: Path,
    universe: dict[str, Any],
    prepared_matrix: dict[str, Any],
) -> dict[str, Any]:
    r630 = _r644()._r630()
    snapshot = r630._snapshot_binding(Path(root), universe, prepared_matrix)
    windows = snapshot["kline_daily_enriched_windows"]
    for fold in _folds():
        window = fold["id"]
        preview = prepared_matrix[window]
        load_start = date.fromisoformat(str(preview["start"]))
        windows[window] = {
            **r630.tree_hash(_paths()["kline"], load_start, fold["end"]),
            "load_start": str(load_start),
            "load_end": str(fold["end"]),
        }
    return snapshot


def _load_prepared_bindings(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    r644 = _r644()
    r630 = r644._r630()
    base = r630._load_fixed_panel_and_prepared(root)
    universe = base["universe"]
    panel, diagnostics = _conditional_panel(
        base["panel"], base["candidate_panel"], universe
    )
    p5 = base["p5"]
    service = base["service"]
    runtime_fixed = base["runtime_fixed"]
    c = _constants()
    fields = tuple(c["score_fields"][variant] for variant in c["variants"])
    prepared_by_window = dict(base["prepared_by_window"])
    prepared_matrix = dict(base["prepared_matrix"])
    score_binding: dict[str, Any] = {}

    for window in c["windows"]:
        base_prepared = base["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R652A prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R652A prepared {window} dates {preview['dates']} != "
                f"{c['expected_prepared_dates'][window]}"
            )
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R652A prepared {window} shape mismatch")
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R652A prepared {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_score_binding_for_prepared(prepared, fields),
        }

    for fold in _folds():
        window = fold["id"]
        base_prepared = r644._r578()._prepare(
            runtime_fixed,
            service,
            panel,
            start=fold["start"],
            end=fold["end"],
        )
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R652A fold {window} symbol count changed")
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R652A fold {window} shape mismatch")
        if date.fromisoformat(str(preview["start"])) > fold["start"]:
            raise RuntimeError(f"R652A fold {window} lacks warmup before signal start")
        if date.fromisoformat(str(preview["end"])) > fold["end"]:
            raise RuntimeError(f"R652A fold {window} prepared end exceeds fold end")
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R652A fold {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_score_binding_for_prepared(prepared, fields),
        }

    r649c_payload = json.loads(_paths()["r649c_result"].read_text(encoding="utf-8"))
    base_digest_checks: dict[str, Any] = {}
    for window in [*c["windows"], *[fold["id"] for fold in _folds()]]:
        expected = r649c_payload["metrics"]["score_binding"][window][
            c["r649c_base_score_field"]
        ]
        actual = score_binding[window][c["score_fields"][c["base_variant"]]]
        base_digest_checks[window] = {
            "expected_r649c": expected,
            "actual_r652a": actual,
            "exact_match": actual == expected,
        }
    if not all(item["exact_match"] for item in base_digest_checks.values()):
        raise RuntimeError(f"R652A base score digest differs from R649C: {base_digest_checks}")
    diagnostics["base_score_digest_vs_r649c"] = base_digest_checks

    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = r644._r636()._runtime_binding()
    source_binding = _source_binding()
    candidate_binding = _candidate_binding()
    input_hashes = r644._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    return {
        **base,
        "panel": panel,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_diagnostics": diagnostics,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
        "input_hashes": input_hashes,
    }


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R652A",
        "research_type": RESEARCH_TYPE,
        "standard_reference": c["standard_reference"],
        "question": (
            "R632-R650 中被 weak/reject/冗余标签处理过的旧因子，在不改变 R649C "
            "K7/w1.5 底座的前提下，能否通过正向/反向方向、残差降权和低权重组合，"
            "提供成本后收益—风险增量？"
        ),
        "hypothesis": (
            "若旧因子仍含核心之外的增量信息，则按冻结方向做核心残差化后，至少一部分"
            "变体应在 train 三折稳定性和 outer 成本后年化超额/超额 Sharpe 上优于 base；"
            "若 quality_value_defensive 的 train/full IC 为负，则 direction=low 的原值"
            "或残差版本应比原 high 方向更合理。若全部变体均无增量，也保留为负知识，"
            "并按 coverage_limited/watch_stateful/reverse_followup 等处置登记。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in c["windows"].items()
        },
        "coverage_window": {
            "start": str(c["coverage_start"]),
            "end": str(c["coverage_end"]),
        },
        "costs": {name: list(values) for name, values in c["costs"].items()},
        "variants": list(c["variants"]),
        "candidate_variants": list(c["candidate_variants"]),
        "variant_slots": c["slot_by_variant"],
        "variant_labels": c["label_by_variant"],
        "factor_by_variant": c["factor_by_variant"],
        "factor_ids": {
            key: c["factor_id_by_variant"][key]
            for key in c["candidate_variants"]
        },
        "weights": c["weight_by_variant"],
        "directions": c["direction_by_variant"],
        "modes": c["mode_by_variant"],
        "factor_directions": c["factor_directions"],
        "factor_orientation_source": c["factor_orientation_source"],
        "quality_value_override": c["quality_value_override"],
        "base": {
            "variant": c["base_variant"],
            "K": c["ep_k"],
            "w": c["ep_w"],
            "fallback_w": 0.0,
            "structural_reference": c["base_structural_reference"],
            "r649c_variant": c["r649c_base_variant"],
        },
        "selection_protocol": {
            "selection_policy": "train_internal_three_fold_return_pareto_then_max_min_excess_sharpe",
            "selection_window": "train_internal_folds_f1_f2_f3",
            "selection_cost": "2x",
            "full_train_2x_ranking": (
                "diagnostic pre-ranking only: annual excess desc, excess Sharpe desc, Calmar desc"
            ),
            "final_selector": (
                "three-fold annual-excess Pareto frontier; within frontier maximize minimum "
                "fold excess Sharpe; tie by three-fold total excess desc; final tie by grid order asc"
            ),
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "outer_bh_filter_used_for_selection": False,
            "grid_size": len(c["candidate_variants"]),
            "grid_order": list(c["candidate_variants"]),
        },
        "statistics": {
            "incremental_series": "daily 2x strategy return minus HS300 return, aligned by date",
            "newey_west_lag": c["nw_lag"],
            "p_value": "one-sided positive normal from boundary-aware Newey-West t",
            "multiple_testing": "Benjamini-Hochberg across all 12 candidates",
            "bh_family": "three train folds pooled, excluding all cross-fold covariance pairs",
            "bootstrap": "moving_block_on_real_equity_curve",
            "bootstrap_block": c["bootstrap_block"],
            "bootstrap_paths": c["bootstrap_paths"],
            "time_concentrated_role": "diagnostic_only_no_veto",
        },
        "run_matrix": _run_matrix_document(),
        "expected_outer_run_count": c["expected_outer_run_count"],
        "expected_fold_run_count": c["expected_fold_run_count"],
        "expected_total_run_count": c["expected_total_run_count"],
        "run_budget_note": (
            "117 outer runs = 13 variants x 9 window/cost runs; 36 train-fold runs = "
            "12 candidates x 3 folds at 2x; total 153 backtest runs"
        ),
        "execution": {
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
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": (
                    "R652A 是固定当前成分池上的纯历史 diagnostic_simulation，"
                    "用于旧因子残差/反向组合诊断，不是新策略声明或 GBM 压力结论。"
                ),
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": len(c["candidate_variants"]),
                "recent_used_for_selection": False,
                "selection_metric": "three_fold_pareto_max_min_excess_sharpe",
                "tie_breaker": "three_fold_total_excess_desc_then_grid_order",
            },
        },
        "performance_priority": {
            "standard": c["standard_reference"],
            "primary": [
                "long_horizon_after_cost_annual_excess",
                "excess_sharpe",
                "excess_sortino",
                "calmar",
                "profit_factor",
                "average_win_loss_ratio",
                "max_drawdown",
                "tracking_error",
                "downside_capture",
                "upside_capture",
                "cost_2x_3x_5x",
            ],
            "diagnostic_only": [
                "monthly_positive_excess_share",
                "worst_month",
                "bootstrap_prob_positive",
                "time_concentrated_top_day_month_share",
                "portfolio_gate_default_tolerance",
            ],
            "no_single_metric_veto": True,
        },
        "negative_signal_policy": {
            "standard": c["standard_reference"],
            "negative_ic_can_be_reversed_in_new_preregistration": True,
            "direction_low_represents_reverse_alpha": True,
            "weight_remains_nonnegative_exposure_budget": True,
            "no_shorting_or_leverage": True,
            "weak_reject_redundant_disposition": (
                "evaluate direct/add, reverse, downweight, residualize, state-gate, industry-neutral; "
                "never delete solely for weak/reject/redundant"
            ),
        },
        "variant_disposition_policy": {
            "all_12_candidates_must_receive_disposition": True,
            "allowed_statuses": [
                "retain_high_return",
                "retain_balanced",
                "watch_stateful",
                "reverse_followup",
                "coverage_limited",
            ],
            "primary_14_gate": "historical comparison only; not the only elimination criterion",
            "portfolio_gate": "incremental.portfolio_gate default tolerances; diagnostic only",
        },
        "portfolio_gate_tolerances": c["portfolio_gate_tolerances"],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _known_limits() -> list[str]:
    return [
        "R652A 是 diagnostic_simulation：fixed_current_constituents、historical_pit_claim=false；当前成分回溯存在选池前视/幸存者偏差。",
        "283 只固定池与 R630 完全一致；窗口、entry70/exit40/rank20/p10/cap3/h60/stop-0.12/equal/open_t+1/无杠杆及成本梯度均冻结。",
        "底座严格复用 R649C 选中的 K7/w1.5：n_active>=7 时 EP 权重 1.5，否则 0；fallback EP=0。base 的 9 outer runs 与分数数组必须逐位匹配 R649C。",
        "12 个候选只加入一个因子；候选权重为非负暴露预算，不是负权重、杠杆或做空。quality_value_defensive 的 direction=low 是本轮显式反向 amendment。",
        "残差化是逐日横截面 rank(candidate) 对 core_score 的带截距 OLS 残差后再次 rank；不使用未来收益、不做 pooled OLS、不按 validation 重定向。",
        "117 个 outer run = 13 variants x 9；另加 36 个 train-fold 2x run（12 candidates x 3 folds），合计 153 个真实 run。任务中的 117 指 outer 评价矩阵。",
        "14 gate 阈值逐字沿用 R578/R630，只作历史对照；未通过不自动删除因子。月度/bootstrap/time_concentrated 只披露。",
        "R651 风格风险收益排序与 incremental.portfolio_gate 默认容差（return 1pp、Sharpe 0.05、MDD 2pp）只作诊断。",
        "所有 12 候选必须获得 retain_high_return/retain_balanced/watch_stateful/reverse_followup/coverage_limited 之一。",
        "数据截止 2026-11-05；不采集、不同步、不联网、不定时。行业历史为 R526 proxy。",
        "没有前向 OOS；结论不构成 active、订单、纸面目标或生产准入。",
    ]


def design_check(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    loaded = _load_prepared_bindings(root)
    c = _constants()
    return {
        "research_id": c["research_id"],
        "research_type": RESEARCH_TYPE,
        "variants": list(c["variants"]),
        "candidate_variants": list(c["candidate_variants"]),
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "score_diagnostics": loaded["score_diagnostics"],
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "snapshot_binding": loaded["snapshot_binding"],
        "runtime_code_sha256": loaded["runtime_code_binding"]["code_sha256"],
        "source_artifact_binding": loaded["source_artifact_binding"],
        "candidate_factor_binding": loaded["candidate_factor_binding"],
        "residual_algorithm": {
            "document": _residual_algorithm_document(),
            "code_sha256": residual_algorithm_code_sha256(),
        },
        "research_standard_sha256": sha256(_project_root() / "docs" / "research-standard.md"),
        "run_matrix": _run_matrix_document(),
        "expected_outer_run_count": c["expected_outer_run_count"],
        "expected_fold_run_count": c["expected_fold_run_count"],
        "expected_total_run_count": c["expected_total_run_count"],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _all_windows() -> dict[str, dict[str, Any]]:
    c = _constants()
    windows = {
        window: {
            "start": str(start),
            "end": str(end),
            "kind": "outer",
            "order": order,
        }
        for order, (window, (start, end)) in enumerate(c["windows"].items())
    }
    for fold in _folds():
        windows[fold["id"]] = {
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "kind": "train_internal_fold",
            "label": fold["label"],
            "order": fold["order"],
        }
    return windows


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R652A preregistration already exists: {paths['prereg']}")
    loaded = _load_prepared_bindings(root)
    c = _constants()
    design = scientific_design()
    gates = _bind_r644()._gate_definitions()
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
        "research_id": c["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": c["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": loaded["input_hashes"],
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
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
                "measured_before_any_return_run": True,
                **loaded["runtime_code_binding"],
            },
            "source_artifact_binding": loaded["source_artifact_binding"],
            "candidate_factor_binding": loaded["candidate_factor_binding"],
            "residual_algorithm_binding": {
                "document": _residual_algorithm_document(),
                "code_sha256": residual_algorithm_code_sha256(),
                "source_sha256": residual_algorithm_code_sha256(),
                "order": ["daily_rank", "daily_ols_residual", "daily_rank"],
            },
            "conditional_injection_semantics": loaded["score_diagnostics"][
                "gate_semantics"
            ],
            "score_diagnostics": loaded["score_diagnostics"],
            "score_semantics": {
                "core_rank_percentile": (
                    "(rank_average - 1) / max(n_non_null - 1, 1), clipped [0,1], "
                    "direction-adjusted"
                ),
                "base": (
                    "n_active>=7: (sum(active core ranks) + 1.5*EP rank) / "
                    "(n_active + 1.5); otherwise pure active core; fallback pure 13 core"
                ),
                "candidate": (
                    "base EP gate unchanged; add one candidate with nonnegative weight "
                    "0.10/0.25/0.50 when candidate rank non-null"
                ),
                "residual": (
                    "candidate direction-adjusted rank -> daily OLS on core_score/100 "
                    "with intercept -> residual -> daily rank percentile high"
                ),
                "null_semantics": (
                    "candidate rank null skipped in numerator and denominator; EP rank "
                    "null skipped; core rank null skipped; all-null row stays null"
                ),
                "variants": list(c["variants"]),
            },
            "run_matrix": _run_matrix_document(),
            "expected_outer_run_count": c["expected_outer_run_count"],
            "expected_fold_run_count": c["expected_fold_run_count"],
            "expected_total_run_count": c["expected_total_run_count"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "section": "1.1",
                "sha256": sha256(_project_root() / "docs" / "research-standard.md"),
            },
        },
        "sample": {
            "coverage": {
                "start": str(c["coverage_start"]),
                "end": str(c["coverage_end"]),
                "sessions": 725,
            },
            **sample_windows,
            "pit_end": "2026-11-05",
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
            "fixed pool is exactly R630 283-symbol selection and coverage/exclusion hashes",
            "R630 kline full + four outer window trees + F1/F2/F3 fold trees, v3 tree, industry hash, membership hash and 73-pair hash are bound",
            "prepared matrix symbols/dates/rows/close_sha256 and all 13 score arrays are measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "R632B/R634A factor definitions, orientation signs, catalog snapshot and custom files are bound before any return run",
            "R630/R632B/R634A/R649C/R650A/R651 runner, preregistration, result and markdown hashes are bound",
            "base K7/w1.5 score arrays and 9 outer runs must match R649C selected variant exactly",
            "base K7 contraction score equals R630 conditional score; fallback equals pure 13-core composite",
            "12 candidate residuals are daily cross-sectional OLS with intercept, minimum 30 names, no forward returns and no pooled OLS",
            "13 variants x four windows x 2x/3x plus full 5x = 117 outer runs; 12 candidates x F1/F2/F3 at 2x = 36 fold runs",
            "final selection uses only three train folds: return Pareto frontier -> max-min excess Sharpe -> three-fold total excess -> grid order",
            "validation/recent/full/BH/portfolio_gate never select or veto a candidate",
            "14 R578/R630 admission checks are copied verbatim and reported for every candidate as historical comparison",
            "all 12 candidates receive a disposition, including coverage_limited/watch_stateful/reverse_followup",
            "pure historical data only, cutoff 2026-11-05; no collection, sync, scheduler or network",
            "output_policy all false/null; no orders, paper target or active version",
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
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    c = _constants()
    if prereg.research_id != c["research_id"] or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R652A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R652A runner hash no longer matches preregistration")
    design = scientific_design()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R652A frozen variant family changed")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R652A selection protocol changed")
    if prereg.parameters.get("factor_directions") != c["factor_directions"]:
        raise RuntimeError("R652A factor directions changed")
    standard_binding = prereg.parameters.get("standard_binding") or {}
    if standard_binding.get("sha256") != sha256(_project_root() / "docs" / "research-standard.md"):
        raise RuntimeError("R652A research-standard binding changed")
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
            raise RuntimeError("R652A prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R652A score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R652A seven-window kline tree binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if loaded["runtime_code_binding"].get("code_sha256") != frozen_runtime.get("code_sha256"):
            raise RuntimeError("R652A runtime code bundle mismatch")
        if loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files"):
            raise RuntimeError("R652A runtime code files mismatch")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R652A source artifact binding changed")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R652A candidate factor binding changed")
        if loaded["score_diagnostics"] != prereg.parameters["score_diagnostics"]:
            raise RuntimeError("R652A score diagnostics changed")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R652A input_hashes changed")
        result.update(loaded)
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    diagnostics = binding["score_diagnostics"]
    checks = {
        "base_score_digest_vs_r649c": all(
            item["exact_match"]
            for item in diagnostics["base_score_digest_vs_r649c"].values()
        ),
        "base_k7_contraction_vs_r630_conditional": diagnostics[
            "base_k7_contraction_vs_r630_conditional"
        ]["exact_float_equal"],
        "base_fallback_equivalence": diagnostics["base_fallback_equivalence"][
            "exact_float_equal"
        ],
        "residual_orthogonality": all(
            all(values.values())
            for values in [
                item["checks"]["raw_residual_orthogonal_to_core"]
                for item in diagnostics["residual_diagnostics"].values()
            ]
        ),
        "residual_daily_mean_zero": all(
            all(values.values())
            for values in [
                item["checks"]["raw_residual_daily_mean_zero"]
                for item in diagnostics["residual_diagnostics"].values()
            ]
        ),
        "all_variant_scores_have_non_null": all(
            item["non_null_ratio"] is not None and item["non_null_ratio"] > 0.0
            for window in diagnostics["variant_score_coverage"].values()
            for item in window.values()
        ),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R652A preflight failed: {checks}")
    return {
        "research_id": _constants()["research_id"],
        "preregistration_sha256": binding["preregistration_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "score_diagnostics": diagnostics,
        "runtime_code_sha256": binding["runtime_code_binding"]["code_sha256"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "checks": checks,
        "expected_outer_run_count": _constants()["expected_outer_run_count"],
        "expected_fold_run_count": _constants()["expected_fold_run_count"],
        "expected_total_run_count": _constants()["expected_total_run_count"],
    }


@lru_cache(maxsize=1)
def _r650_helpers() -> Any:
    module = _r650a()
    module._constants = _constants
    return module


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _r644()._r554()._curve_returns(run["curve"])


def _aligned_daily_excess(run: dict[str, Any], hs300: dict[str, float]) -> tuple[list[str], np.ndarray]:
    strategy = _r644()._r554()._curve_returns(run["curve"])
    days = sorted(set(strategy).intersection(hs300))
    values = np.asarray(
        [float(strategy[day]) - float(hs300[day]) for day in days],
        dtype=np.float64,
    )
    return days, values


def _performance_row(run: dict[str, Any], hs300: dict[str, float], window: str, cost: str) -> dict[str, Any]:
    return _r650_helpers()._performance_row(run, hs300, window, cost)


def _aggregate_fold_point(
    variant: str,
    order: int,
    fold_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    c = _constants()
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
            "performance": fold_runs[fold["id"]].get("performance"),
            "trade_count": fold_runs[fold["id"]]["trade_count"],
        }
        for fold in folds
    }
    excess_annual = [float(fold_rows[fold["id"]]["metrics"]["excess_hs300_annual"]) for fold in folds]
    excess_sharpe = [float(fold_rows[fold["id"]]["metrics"]["excess_sharpe"]) for fold in folds]
    mdds = [float(fold_rows[fold["id"]]["stats"]["max_drawdown"]) for fold in folds]
    total_strategy = math.prod(
        1.0 + float(fold_rows[fold["id"]]["stats"]["total_return"]) for fold in folds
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
        "variant": variant,
        "slot": c["slot_by_variant"][variant],
        "label": c["label_by_variant"][variant],
        "params": {
            "variant": variant,
            "factor_id": c["factor_id_by_variant"][variant],
            "direction": c["direction_by_variant"][variant],
            "mode": c["mode_by_variant"][variant],
            "weight": c["weight_by_variant"][variant],
        },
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
            fold["id"]: round(mdds[index], 10) for index, fold in enumerate(folds)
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


def _pareto_frontier(points: list[dict[str, Any]], dimensions: tuple[str, ...]) -> list[str]:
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


def _calmar_from_stats(stats: dict[str, Any]) -> float | None:
    annual = stats.get("annual_return")
    mdd = stats.get("max_drawdown")
    if isinstance(annual, (int, float)) and isinstance(mdd, (int, float)) and mdd < 0.0:
        return float(annual) / abs(float(mdd))
    return None


def _full_train_ranking(points: list[dict[str, Any]], runs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for point in points:
        variant = point["parameter"]
        run = runs[f"{variant}|train|2x"]
        rows.append(
            {
                "rank": None,
                "variant": variant,
                "slot": point["slot"],
                "label": point["label"],
                "train_annual_excess_hs300": run["metrics"].get("excess_hs300_annual"),
                "train_excess_sharpe": run["metrics"].get("excess_sharpe"),
                "train_calmar": _calmar_from_stats(run["stats"]),
                "train_annual_return": run["stats"].get("annual_return"),
                "train_max_drawdown": run["stats"].get("max_drawdown"),
                "grid_order": point["order"],
            }
        )
    rows.sort(
        key=lambda row: (
            -float(row["train_annual_excess_hs300"] or -1e9),
            -float(row["train_excess_sharpe"] or -1e9),
            -float(row["train_calmar"] or -1e9),
            int(row["grid_order"]),
        )
    )
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return rows


def _select_three_fold(points: list[dict[str, Any]]) -> dict[str, Any]:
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
    frontier = set(_pareto_frontier(transformed, ("f1", "f2", "f3")))
    frontier_points = [point for point in points if point["parameter"] in frontier]
    if not frontier_points:
        raise RuntimeError("R652A no three-fold return Pareto candidate")
    selected = max(
        frontier_points,
        key=lambda point: (
            float(point["min_excess_sharpe"]),
            float(point["total_excess_hs300"]),
            -int(point["order"]),
        ),
    )
    for point in points:
        point["three_fold_return_pareto_member"] = point["parameter"] in frontier
        point["selection_eligible"] = point["parameter"] in frontier
        point["selected"] = point["parameter"] == selected["parameter"]
        point["selection_rank"] = None
    ranked = sorted(
        frontier_points,
        key=lambda point: (
            -float(point["min_excess_sharpe"]),
            -float(point["total_excess_hs300"]),
            int(point["order"]),
        ),
    )
    for rank, point in enumerate(ranked, start=1):
        point["selection_rank"] = rank
    return {
        "selection_policy": "train_internal_three_fold_return_pareto_then_max_min_excess_sharpe",
        "return_pareto_frontier": sorted(frontier),
        "selected_parameter": selected["parameter"],
        "selected_variant": selected["parameter"],
        "selected_point": selected,
        "ranking_within_frontier": [
            {
                "rank": rank,
                "variant": point["parameter"],
                "slot": point["slot"],
                "min_excess_sharpe": point["min_excess_sharpe"],
                "mean_excess_sharpe": point["mean_excess_sharpe"],
                "mean_excess_hs300_annual": point["mean_excess_hs300_annual"],
                "total_excess_hs300": point["total_excess_hs300"],
                "worst_fold_max_drawdown": point["worst_fold_max_drawdown"],
            }
            for rank, point in enumerate(ranked, start=1)
        ],
        "points": points,
    }


def _attach_bh_fdr(points: list[dict[str, Any]], fold_daily_excess: dict[str, dict[str, list[float]]]) -> dict[str, Any]:
    c = _constants()
    r649c = _r649c()
    p_values = []
    for point in points:
        variant = point["parameter"]
        result = r649c._boundary_aware_newey_west(
            [fold_daily_excess[variant][fold["id"]] for fold in _folds()],
            lag=int(c["nw_lag"]),
        )
        point["pooled_train_nw20"] = result
        if result.get("p_value") is None:
            raise RuntimeError(f"R652A missing pooled NW p-value for {variant}")
        p_values.append(float(result["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        if q_value is None:
            raise RuntimeError(f"R652A missing BH q-value for {point['parameter']}")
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
        "q_le_0_20": [point["parameter"] for point in points if point["bh_significant_q_le_0_20"]],
        "selected": {
            "parameter": selected["parameter"],
            "p_value": selected["p_value"],
            "q_value": selected["q_value"],
            "q_le_0_20": selected["bh_significant_q_le_0_20"],
        },
        "role": "statistical_support_only_not_a_single_metric_veto_per_2026_12_09_section_1_1",
    }


def _profile_gate_input(profile: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    return {
        "full_2x": {
            "annual_return": float(profile["annualized_return"]),
            "total_return": float(profile["total_return"]),
            "sharpe": float(profile["sharpe"]),
            "max_drawdown": float(profile["max_drawdown"]),
        },
        "recent_2x": {
            "annual_return": float(profile["annualized_return"]),
            "total_return": float(profile["total_return"]),
            "sharpe": float(profile["sharpe"]),
            "max_drawdown": float(profile["max_drawdown"]),
        },
        "full_3x": {
            "annual_return": float(profile["annualized_return"]),
            "total_return": float(profile["total_return"]),
            "sharpe": float(profile["sharpe"]),
            "max_drawdown": float(profile["max_drawdown"]),
        },
    }


def _profile_gate_input_for_windows(
    profiles: Mapping[str, Mapping[str, Mapping[str, Any]]]
) -> dict[str, dict[str, float]]:
    full = profiles["full"]["2x"]
    recent = profiles["recent"]["2x"]
    full_3x = profiles["full"]["3x"]
    return {
        "full_2x": {
            "annual_return": float(full["annualized_return"]),
            "total_return": float(full["total_return"]),
            "sharpe": float(full["sharpe"]),
            "max_drawdown": float(full["max_drawdown"]),
        },
        "recent_2x": {
            "annual_return": float(recent["annualized_return"]),
            "total_return": float(recent["total_return"]),
            "sharpe": float(recent["sharpe"]),
            "max_drawdown": float(recent["max_drawdown"]),
        },
        "full_3x": {
            "annual_return": float(full_3x["annualized_return"]),
            "total_return": float(full_3x["total_return"]),
            "sharpe": float(full_3x["sharpe"]),
            "max_drawdown": float(full_3x["max_drawdown"]),
        },
    }


def _static_gate_input() -> dict[str, dict[str, float]]:
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    static = r630["metrics"]["variants"]["static_equal"]

    def item(window: str, cost: str) -> dict[str, float]:
        row = static[window][cost]
        stats = row["stats"]
        return {
            "annual_return": float(stats["annual_return"]),
            "total_return": float(stats["total_return"]),
            "sharpe": float(stats["sharpe"]),
            "max_drawdown": float(stats["max_drawdown"]),
        }

    return {
        "full_2x": item("full", "2x"),
        "recent_2x": item("recent", "2x"),
        "full_3x": item("full", "3x"),
    }


def _risk_reward_analysis(
    runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    c = _constants()
    r651 = _r651()
    profiles: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in c["variants"]:
        profiles[variant] = {}
        for window, costs in c["costs"].items():
            profiles[variant][window] = {}
            for cost in costs:
                run = runs[f"{variant}|{window}|{cost}"]
                start, end = c["windows"][window]
                profiles[variant][window][cost] = r651._performance_profile(
                    run["curve"],
                    run.get("trades") or [],
                    hs300,
                    start=start,
                    end=end,
                )
    base = c["base_variant"]
    relative_to_base: dict[str, Any] = {}
    for variant in c["candidate_variants"]:
        relative_to_base[variant] = {}
        for window, costs in c["costs"].items():
            relative_to_base[variant][window] = {}
            for cost in costs:
                relative_to_base[variant][window][cost] = r651._relative_to_baseline(
                    profiles[variant][window][cost],
                    profiles[base][window][cost],
                )
    ranking_rows = []
    for order, variant in enumerate(c["variants"]):
        profile = profiles[variant]["full"]["2x"]
        ranking_rows.append(
            {
                "variant": variant,
                "slot": c["slot_by_variant"][variant],
                "label": c["label_by_variant"][variant],
                "full_2x_annualized_return": profile["annualized_return"],
                "full_2x_annualized_excess": profile["annualized_excess"],
                "full_2x_excess_sharpe": profile["excess_sharpe"],
                "full_2x_sortino": profile["sortino"],
                "full_2x_calmar": profile["calmar"],
                "full_2x_max_drawdown": profile["max_drawdown"],
                "full_2x_tracking_error": profile["tracking_error"],
                "full_2x_avg_win_loss_ratio": profile["avg_win_loss_ratio"],
                "full_2x_profit_factor": profile["profit_factor"],
                "full_2x_win_rate": profile["win_rate"],
                "grid_order": order,
            }
        )
    ranking_rows.sort(
        key=lambda row: (
            -float(row["full_2x_annualized_excess"] or -1e9),
            -float(row["full_2x_excess_sharpe"] or -1e9),
            -float(row["full_2x_calmar"] or -1e9),
            -float(row["full_2x_max_drawdown"] or -1e9),
            int(row["grid_order"]),
        )
    )
    for rank, row in enumerate(ranking_rows, start=1):
        row["rank"] = rank

    base_gate = _profile_gate_input_for_windows(profiles[base])
    static_gate = _static_gate_input()
    tolerances = c["portfolio_gate_tolerances"]
    portfolio_gate_vs_base: dict[str, Any] = {}
    portfolio_gate_vs_static13: dict[str, Any] = {}
    for variant in c["candidate_variants"]:
        candidate_gate = _profile_gate_input_for_windows(profiles[variant])
        portfolio_gate_vs_base[variant] = {
            **portfolio_gate(
                base_gate,
                candidate_gate,
                return_tolerance=float(tolerances["return_tolerance"]),
                sharpe_tolerance=float(tolerances["sharpe_tolerance"]),
                drawdown_tolerance=float(tolerances["drawdown_tolerance"]),
            ),
            "baseline": base,
            "diagnostic_only": True,
            "veto": False,
            "note": "incremental.portfolio_gate default tolerances; diagnostic only",
        }
        portfolio_gate_vs_static13[variant] = {
            **portfolio_gate(
                static_gate,
                candidate_gate,
                return_tolerance=float(tolerances["return_tolerance"]),
                sharpe_tolerance=float(tolerances["sharpe_tolerance"]),
                drawdown_tolerance=float(tolerances["drawdown_tolerance"]),
            ),
            "baseline": "R630 static_equal",
            "diagnostic_only": True,
            "veto": False,
            "note": "R651-style comparison to static13; diagnostic only",
        }
    return {
        "profiles": profiles,
        "relative_to_base_k7": relative_to_base,
        "ranking": {
            "rule": "full_2x annualized_excess desc, excess_sharpe desc, calmar desc, max_drawdown desc, grid order",
            "rows": ranking_rows,
        },
        "portfolio_gate_vs_base_k7": portfolio_gate_vs_base,
        "portfolio_gate_vs_static13": portfolio_gate_vs_static13,
        "portfolio_gate_tolerances": tolerances,
        "diagnostic_only": True,
        "veto": False,
    }


def _risk_improvement_vs_base(
    candidate: Mapping[str, Any], base: Mapping[str, Any]
) -> dict[str, Any]:
    mdd_delta = float(candidate["max_drawdown"]) - float(base["max_drawdown"])
    te_delta = float(candidate["tracking_error"]) - float(base["tracking_error"])
    downside_delta = float(candidate["downside_capture"]) - float(base["downside_capture"])
    sortino_delta = float(candidate["sortino"]) - float(base["sortino"])
    calmar_delta = float(candidate["calmar"]) - float(base["calmar"])
    return {
        "mdd_delta_full_2x": round(mdd_delta, 10),
        "tracking_error_delta_full_2x": round(te_delta, 10),
        "downside_capture_delta_full_2x": round(downside_delta, 10),
        "sortino_delta_full_2x": round(sortino_delta, 10),
        "calmar_delta_full_2x": round(calmar_delta, 10),
        "risk_improvement": bool(
            mdd_delta >= 0.005
            or te_delta <= -0.005
            or downside_delta <= -0.05
            or sortino_delta >= 0.05
            or calmar_delta >= 0.05
        ),
    }


def _candidate_dispositions(
    selected_variant: str,
    gate_results: dict[str, Any],
    risk_reward: dict[str, Any],
    score_diagnostics: dict[str, Any],
) -> list[dict[str, Any]]:
    c = _constants()
    base_profile = risk_reward["profiles"][c["base_variant"]]["full"]["2x"]
    rows = []
    for order, variant in enumerate(c["candidate_variants"]):
        profile = risk_reward["profiles"][variant]["full"]["2x"]
        train_profile = risk_reward["profiles"][variant]["train"]["2x"]
        validation_profile = risk_reward["profiles"][variant]["validation"]["2x"]
        recent_profile = risk_reward["profiles"][variant]["recent"]["2x"]
        coverage = min(
            float(item["non_null_ratio"] or 0.0)
            for window in score_diagnostics["variant_score_coverage"].values()
            for variant_key, item in window.items()
            if variant_key == variant
        )
        gate_pass = bool(gate_results[variant]["pass"])
        pg_base = risk_reward["portfolio_gate_vs_base_k7"][variant]
        pg_static = risk_reward["portfolio_gate_vs_static13"][variant]
        risk = _risk_improvement_vs_base(profile, base_profile)
        full_excess = float(profile["annualized_excess"])
        train_excess = float(train_profile["annualized_excess"])
        validation_excess = float(validation_profile["annualized_excess"])
        recent_excess = float(recent_profile["annualized_excess"])
        excess_sharpe_delta = float(profile["excess_sharpe"]) - float(base_profile["excess_sharpe"])
        if coverage < 0.75:
            status = "coverage_limited"
            reason = f"候选 rank 覆盖率最低 {coverage:.4f} < 0.75，先补数据/覆盖后再评。"
        elif variant == selected_variant:
            status = (
                "retain_high_return"
                if full_excess >= 0.0 and excess_sharpe_delta >= 0.0
                else "retain_balanced"
            )
            reason = (
                "train 三折 Pareto + max-min excess Sharpe 选中；"
                f"full 2x 年化超额 {full_excess:+.4f}，excess Sharpe 相对底座 {excess_sharpe_delta:+.4f}。"
            )
        elif full_excess < 0.0 and train_excess < 0.0:
            status = "reverse_followup"
            reason = (
                "train 与 full 年化超额均为负，保留为反向/状态化后续，不删除；"
                f" train={train_excess:+.4f}, full={full_excess:+.4f}。"
            )
        elif train_excess > 0.0 and validation_excess < 0.0:
            status = "watch_stateful"
            reason = (
                "train 为正、validation 翻转；保留为状态化/门控候选，不用单窗否决；"
                f" train={train_excess:+.4f}, validation={validation_excess:+.4f}。"
            )
        elif risk["risk_improvement"] or pg_base["pass"] or pg_static["pass"] or gate_pass:
            status = "retain_balanced"
            reason = (
                "收益未成为全局最高，但风险补偿/portfolio_gate/14 gate 至少一项支持保留；"
                f" risk_improvement={risk['risk_improvement']}, pg_base={pg_base['pass']}, "
                f"pg_static={pg_static['pass']}, gate={gate_pass}。"
            )
        else:
            status = "watch_stateful"
            reason = (
                "当前成本后收益与风险增量不足，但不满足删除条件；保留为状态化/后续复核候选。"
                f" train={train_excess:+.4f}, full={full_excess:+.4f}, "
                f"validation={validation_excess:+.4f}, recent={recent_excess:+.4f}。"
            )
        rows.append(
            {
                "variant": variant,
                "slot": c["slot_by_variant"][variant],
                "label": c["label_by_variant"][variant],
                "factor_id": c["factor_id_by_variant"][variant],
                "direction": c["direction_by_variant"][variant],
                "mode": c["mode_by_variant"][variant],
                "weight": c["weight_by_variant"][variant],
                "status": status,
                "reason": reason,
                "selected": variant == selected_variant,
                "coverage_min": round(coverage, 10),
                "full_2x_annualized_excess": round(full_excess, 10),
                "train_2x_annualized_excess": round(train_excess, 10),
                "validation_2x_annualized_excess": round(validation_excess, 10),
                "recent_2x_annualized_excess": round(recent_excess, 10),
                "full_2x_excess_sharpe": profile["excess_sharpe"],
                "full_2x_max_drawdown": profile["max_drawdown"],
                "gate_pass": gate_pass,
                "portfolio_gate_vs_base_pass": bool(pg_base["pass"]),
                "portfolio_gate_vs_static13_pass": bool(pg_static["pass"]),
                "risk_improvement": risk,
                "grid_order": order,
            }
        )
    return rows


def _evaluate_all_gates(
    runs: dict[str, dict[str, Any]],
    relative: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    c = _constants()
    r644 = _bind_r644()
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    control_relative = r630["metrics"]["control_relative_metrics"]
    gates = r644._gate_definitions()
    per_variant: dict[str, Any] = {}
    for variant in c["variants"]:
        per_variant[variant] = r644._evaluate_gate(
            runs,
            variant,
            "static13_control",
            relative[variant],
            control_relative,
            hs300,
            equal_weight,
            gates,
            "static",
        )
    return {
        "control_variant": "R630 static_equal (static13_control)",
        "gate_definitions": gates,
        "gate_table_row_count": 14,
        "per_variant": per_variant,
        "pass_count": sum(1 for item in per_variant.values() if item["pass"]),
        "variant_count": len(per_variant),
        "historical_comparison_only": True,
        "note": "14 gate 不作唯一淘汰标准；全部 12 候选与 base 都保留处置。",
    }


def _bootstrap_for_variants(
    runs: dict[str, dict[str, Any]],
    variants: list[str],
) -> dict[str, Any]:
    c = _constants()
    return {
        variant: {
            window: bootstrap_equity_curve(
                runs[f"{variant}|{window}|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=c["bootstrap_seeds"][f"{window}_2x"],
            )
            for window in ("train", "validation", "recent", "full")
        }
        for variant in variants
    }


def _beta_alpha_disclosure(
    runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    c = _constants()
    r650 = _r650_helpers()
    return {
        "window": "validation_2x",
        "method": "newey_west_hac_lag20_ols_daily_excess_on_hs300",
        "results": {
            variant: r650._beta_alpha_validation(
                runs[f"{variant}|validation|2x"], hs300
            )
            for variant in c["variants"]
        },
        "note": "每个变体独立做 NW20 beta/alpha 分解；不改变选参或 gate。",
    }


def _strategy_correlations(
    runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    c = _constants()
    r650 = _r650_helpers()
    base = runs[f"{c['base_variant']}|full|2x"]
    rows = {}
    for variant in c["candidate_variants"]:
        rows[variant] = r650._strategy_return_corr(
            runs[f"{variant}|full|2x"], base
        )
    return {
        "baseline": c["base_variant"],
        "full_2x": rows,
        "note": "收益曲线相关与 tracking-error 差异只作增量披露。",
    }


def _selected_profile_summary(
    selected_variant: str,
    runs: dict[str, dict[str, Any]],
    risk_reward: dict[str, Any],
) -> dict[str, Any]:
    c = _constants()
    profiles = risk_reward["profiles"][selected_variant]
    windows = {
        window: {
            cost: profiles[window][cost] for cost in c["costs"][window]
        }
        for window in ("full", "train", "validation", "recent")
    }
    full_2x = profiles["full"]["2x"]
    full_3x = profiles["full"]["3x"]
    full_5x = profiles["full"]["5x"]
    return {
        "selected_variant": selected_variant,
        "windows": windows,
        "primary_profile": {
            "full_2x": full_2x,
            "full_3x": full_3x,
            "full_5x": full_5x,
            "train_2x": profiles["train"]["2x"],
            "validation_2x": profiles["validation"]["2x"],
            "recent_2x": profiles["recent"]["2x"],
        },
        "cost_degradation": {
            "annual_excess_3x_minus_2x": (
                float(full_3x["annualized_excess"]) - float(full_2x["annualized_excess"])
            ),
            "annual_excess_5x_minus_2x": (
                float(full_5x["annualized_excess"]) - float(full_2x["annualized_excess"])
            ),
            "annual_return_3x_minus_2x": (
                float(full_3x["annualized_return"]) - float(full_2x["annualized_return"])
            ),
            "annual_return_5x_minus_2x": (
                float(full_5x["annualized_return"]) - float(full_2x["annualized_return"])
            ),
        },
        "reporting_policy": (
            "收益优先；MDD 不单独淘汰，需与收益、Sharpe/Sortino、Calmar、"
            "盈亏比、tracking error 和成本后表现联合解释。"
        ),
    }


def _selected_relative_summary(
    selected_variant: str,
    risk_reward: dict[str, Any],
) -> dict[str, Any]:
    profiles = risk_reward["profiles"][selected_variant]
    return {
        "full_2x": profiles["full"]["2x"],
        "full_3x": profiles["full"]["3x"],
        "full_5x": profiles["full"]["5x"],
        "train_2x": profiles["train"]["2x"],
        "validation_2x": profiles["validation"]["2x"],
        "recent_2x": profiles["recent"]["2x"],
    }


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    binding = _verify_binding(root, with_prepared=True)
    c = _constants()
    r644 = _r644()
    r630 = r644._r630()
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    score_diagnostics = binding["score_diagnostics"]
    hs300 = r644._r554()._load_hs300_returns(service)
    equal_weight = r644._r554()._load_equal_weight_returns(candidate_panel)
    r649c_payload = json.loads(_paths()["r649c_result"].read_text(encoding="utf-8"))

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
        label = f"r652a_{phase}_{variant}_{window}_{cost}"
        print(f"R652A: running {label}", flush=True)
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
            raise RuntimeError(f"R652A formal evidence failed: {label}")
        manifest_path = _paths()["data"] / formal["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != formal["manifest_sha256"]:
            raise RuntimeError(f"R652A manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R652A run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R652A run code files mismatch: {manifest_path}")
        run["manifest_path"] = formal["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = formal["run_id"]
        run["variant"] = variant
        run["phase"] = phase
        run["window"] = window
        run["cost"] = cost
        run["metrics"] = r630._run_metrics(run, hs300, equal_weight)
        run["performance"] = _performance_row(run, hs300, window, cost)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    # === 1. 36 train-internal fold runs for 12 candidates at 2x ===
    fold_runs_by_variant: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in c["candidate_variants"]:
        fold_runs_by_variant[variant] = {}
        for fold in _folds():
            fold_runs_by_variant[variant][fold["id"]] = register_run(
                phase="trainfold",
                variant=variant,
                window=fold["id"],
                cost="2x",
                start=fold["start"],
                end=fold["end"],
            )
    if len(runs) != c["expected_fold_run_count"]:
        raise RuntimeError(f"R652A fold run count {len(runs)} != 36")

    points = [
        _aggregate_fold_point(variant, order, fold_runs_by_variant[variant])
        for order, variant in enumerate(c["candidate_variants"])
    ]
    fold_daily_excess_values = {
        variant: {
            fold["id"]: _aligned_daily_excess(
                fold_runs_by_variant[variant][fold["id"]], hs300
            )[1].tolist()
            for fold in _folds()
        }
        for variant in c["candidate_variants"]
    }
    selection = _select_three_fold(points)
    selected_variant = str(selection["selected_variant"])
    bh_fdr = _attach_bh_fdr(points, fold_daily_excess_values)
    print(f"R652A: selected {selected_variant}", flush=True)

    # === 2. 117 outer runs: 13 variants x 9 window/cost runs ===
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            start, end = c["windows"][window]
            for cost in costs:
                register_run(
                    phase="outer",
                    variant=variant,
                    window=window,
                    cost=cost,
                    start=start,
                    end=end,
                )
    if len(runs) != c["expected_total_run_count"]:
        raise RuntimeError(f"R652A total run count {len(runs)} != 153")

    relative = {
        variant: r644._relative_metrics_for_variant(
            variant, runs, hs300, equal_weight
        )
        for variant in c["variants"]
    }
    base_structural = r644._compare_run_variant(
        label="r652a_base_k7_w1p5_vs_r649c_selected_outer",
        variant=c["base_variant"],
        actual_runs=runs,
        expected_variant=r649c_payload["metrics"]["selected_outer"],
        actual_relative=relative[c["base_variant"]],
        expected_relative=r649c_payload["metrics"]["selected_relative_metrics"],
    )
    if not base_structural["pass"]:
        raise RuntimeError(
            f"R652A base K7/w1.5 vs R649C structural check failed: {base_structural['mismatches']}"
        )
    print("R652A: base K7/w1.5 matches R649C selected outer 9/9", flush=True)

    all_gates = _evaluate_all_gates(runs, relative, hs300, equal_weight)
    selected_gate = all_gates["per_variant"][selected_variant]
    risk_reward = _risk_reward_analysis(runs, hs300)
    selected_profile = _selected_profile_summary(selected_variant, runs, risk_reward)
    selected_relative_summary = _selected_relative_summary(selected_variant, risk_reward)
    dispositions = _candidate_dispositions(
        selected_variant, all_gates["per_variant"], risk_reward, score_diagnostics
    )
    beta_alpha = _beta_alpha_disclosure(runs, hs300)
    correlations = _strategy_correlations(runs)
    full_train_ranking = _full_train_ranking(points, runs)

    # === 3. Standard validation: real generic selector + bootstrap + artifacts ===
    parameter_mc_diagnostic = _r649c()._parameter_mc_diagnostic(points)
    generic_selected = parameter_mc_diagnostic["selected"]
    if generic_selected is None:
        raise RuntimeError("R652A generic parameter selector returned no diagnostic selection")
    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": c["bootstrap_block"],
        "bootstrap_paths": c["bootstrap_paths"],
        "not_gated": True,
        "windows": {
            "train_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|train|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=c["bootstrap_seeds"]["train_2x"],
            ),
            "validation_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|validation|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=c["bootstrap_seeds"]["validation_2x"],
            ),
            "recent_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|recent|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=c["bootstrap_seeds"]["recent_2x"],
            ),
            "full_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|full|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=c["bootstrap_seeds"]["full_2x"],
            ),
        },
    }
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r652a_parameter_plots_") as raw_dir:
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
            prefix="r652a_factor_reuse_residual_grid_parameter",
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
        raise RuntimeError(f"R652A standard validation failed: {checked['errors']}")

    # === 4. Public tables and manifests ===
    outer_public = {
        variant: {
            window: {
                cost: r644._public_run(runs[f"{variant}|{window}|{cost}"])
                for cost in costs
            }
            for window, costs in c["costs"].items()
        }
        for variant in c["variants"]
    }
    fold_public = {
        variant: {
            fold["id"]: r644._public_run(fold_runs_by_variant[variant][fold["id"]])
            for fold in _folds()
        }
        for variant in c["candidate_variants"]
    }
    selected_outer_public = outer_public[selected_variant]

    run_manifests = [
        {
            "phase": "train_fold",
            "variant": variant,
            "window": fold["id"],
            "cost": "2x",
            "run_id": fold_runs_by_variant[variant][fold["id"]]["run_id"],
            "manifest_path": fold_runs_by_variant[variant][fold["id"]]["manifest_path"],
            "manifest_sha256": fold_runs_by_variant[variant][fold["id"]]["manifest_sha256"],
        }
        for variant in c["candidate_variants"]
        for fold in _folds()
    ] + [
        {
            "phase": "outer",
            "variant": variant,
            "window": window,
            "cost": cost,
            "run_id": runs[f"{variant}|{window}|{cost}"]["run_id"],
            "manifest_path": runs[f"{variant}|{window}|{cost}"]["manifest_path"],
            "manifest_sha256": runs[f"{variant}|{window}|{cost}"]["manifest_sha256"],
        }
        for variant in c["variants"]
        for window, costs in c["costs"].items()
        for cost in costs
    ]
    if len(run_manifests) != c["expected_total_run_count"]:
        raise RuntimeError(f"R652A manifest count {len(run_manifests)} != 153")

    candidate_outer_table = []
    for row in risk_reward["ranking"]["rows"]:
        variant = row["variant"]
        if variant == c["base_variant"]:
            continue
        candidate_outer_table.append(
            {
                **row,
                "full_2x": risk_reward["profiles"][variant]["full"]["2x"],
                "full_3x": risk_reward["profiles"][variant]["full"]["3x"],
                "full_5x": risk_reward["profiles"][variant]["full"]["5x"],
                "train_2x": risk_reward["profiles"][variant]["train"]["2x"],
                "validation_2x": risk_reward["profiles"][variant]["validation"]["2x"],
                "recent_2x": risk_reward["profiles"][variant]["recent"]["2x"],
                "relative_to_base_k7": risk_reward["relative_to_base_k7"][variant],
                "gate": all_gates["per_variant"][variant],
                "portfolio_gate_vs_base": risk_reward["portfolio_gate_vs_base_k7"][variant],
                "portfolio_gate_vs_static13": risk_reward["portfolio_gate_vs_static13"][variant],
            }
        )

    quality_rows = [
        row for row in dispositions if row["factor_id"] == "uf_quality_value_defensive"
    ]
    quality_negative_result = {
        "source": "R632B raw train IC=-0.013844, full IC=-0.008049; declared high overridden to low",
        "rows": [
            {
                **row,
                "raw_train_ic": c["quality_value_override"]["r632b_train_ic"],
                "raw_full_ic": c["quality_value_override"]["r632b_full_ic"],
            }
            for row in quality_rows
        ],
    }

    selected_gate_pass = bool(selected_gate["pass"])
    conclusion = "diagnostic_only"
    research_gate_conclusion = (
        "selected_variant_passed_all_14_checks_diagnostic_only"
        if selected_gate_pass
        else "selected_variant_failed_14_checks_but_retained_by_section_1_1_disposition_policy"
    )
    negative: list[str] = []
    if selected_gate["failed"]:
        negative.extend(
            f"selected {selected_variant} gate fail: {row['gate']}={row['display']} ({row['gap']})"
            for row in selected_gate["failed_details"]
        )
    else:
        negative.append(f"selected {selected_variant}: all 14 primary checks passed (diagnostic only)")
    if not bh_fdr["selected"]["q_le_0_20"]:
        negative.append(
            f"selected BH-FDR q={bh_fdr['selected']['q_value']:.10f} > 0.20; "
            "statistical support not met, but per §1.1 not a single-metric veto."
        )
    negative.append(
        f"all 12 candidates retained with dispositions: "
        f"{ {status: sum(1 for row in dispositions if row['status'] == status) for status in ('retain_high_return', 'retain_balanced', 'watch_stateful', 'reverse_followup', 'coverage_limited')} }"
    )
    for row in dispositions:
        if row["status"] in {"watch_stateful", "reverse_followup", "coverage_limited"}:
            negative.append(
                f"{row['slot']} {row['variant']} -> {row['status']}: {row['reason']}"
            )

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "research_standard": {
            "path": "docs/research-standard.md",
            "section": "1.1 收益目标、风险预算与因子再利用",
            "sha256": sha256(_project_root() / "docs" / "research-standard.md"),
        },
        "universe": universe,
        "coverage": coverage,
        "fold_points": points,
        "selection": selection,
        "full_train_2x_ranking": full_train_ranking,
        "bh_fdr": bh_fdr,
        "outer": outer_public,
        "fold": fold_public,
        "selected_outer": selected_outer_public,
        "selected_relative_metrics": selected_relative_summary,
        "selected_risk_return_profile": selected_profile,
        "risk_reward": risk_reward,
        "candidate_outer_table": candidate_outer_table,
        "gate": all_gates,
        "dispositions": dispositions,
        "quality_value_reverse_result": quality_negative_result,
        "beta_alpha_validation": beta_alpha,
        "strategy_correlations": correlations,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": parameter_mc_diagnostic,
        "bootstrap": bootstrap,
        "run_count": len(runs),
        "outer_run_count": c["expected_outer_run_count"],
        "fold_run_count": c["expected_fold_run_count"],
        "run_manifests": run_manifests,
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "score_diagnostics": score_diagnostics,
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "residual_algorithm_binding": {
            "document": _residual_algorithm_document(),
            "code_sha256": residual_algorithm_code_sha256(),
        },
        "structural_checks": {
            "base_k7_w1p5_outer_9_vs_r649c": base_structural,
            "base_score_digest_vs_r649c": score_diagnostics["base_score_digest_vs_r649c"],
            "base_k7_contraction_vs_r630_conditional": score_diagnostics[
                "base_k7_contraction_vs_r630_conditional"
            ],
            "base_fallback_equivalence": score_diagnostics["base_fallback_equivalence"],
        },
        "diagnostic_policy": {
            "monthly": "diagnostic_only_no_veto",
            "bootstrap": "diagnostic_only_no_veto",
            "time_concentrated": "diagnostic_only_no_veto",
            "bh_fdr": "statistical_support_only_no_veto",
            "portfolio_gate": "diagnostic_only_no_veto",
            "cost_5x": "stress_disclosure_only",
        },
    }
    gate_results: dict[str, Any] = {
        "selected_variant": selected_variant,
        "selected_gate": selected_gate,
        "selected_gate_pass": selected_gate_pass,
        "research_gate_conclusion": research_gate_conclusion,
        "all_variant_gates": all_gates,
        "bh_fdr_selected": bh_fdr["selected"],
        "base_structural_check": base_structural,
        "disposition_status_counts": {
            status: sum(1 for row in dispositions if row["status"] == status)
            for status in ("retain_high_return", "retain_balanced", "watch_stateful", "reverse_followup", "coverage_limited")
        },
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": c["research_id"],
            "research_type": RESEARCH_TYPE,
            "runner": c["runner"],
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                binding["source_artifact_binding"][name]["result_sha256"]
                for name in ("r630", "r632b", "r634a", "r649c", "r650a", "r651")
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
    markdown = _render_markdown(
        {
            "research_id": c["research_id"],
            "conclusion": conclusion,
            "research_gate_conclusion": research_gate_conclusion,
            "metrics": metrics,
            "gate_results": gate_results,
            "known_limits": _known_limits(),
            "negative_knowledge": negative,
            "generated_at": generated_at,
        }
    )
    published = _publish_with_retry(
        result=result,
        markdown=markdown,
        attachments=[(name, content) for name, content in attachment_bytes.items()],
    )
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
        "published": published.__dict__,
        "classification_amendment": amendment,
        "metrics": metrics,
        "gate_results": gate_results,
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
                operation="r652a_factor_reuse_residual_grid_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R652A: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _append_classification_amendment(
    result: dict[str, Any], ledger_record_id: str
) -> dict[str, Any]:
    path = _paths()["amendment"]
    lock_path = _paths()["data"] / "factor_research" / "ledger" / ".write.lock"
    runner = _constants()["runner"]
    for attempt in range(10):
        try:
            with FileLock(lock_path):
                payload = json.loads(path.read_text(encoding="utf-8"))
                rows = [
                    row for row in payload.get("rows", [])
                    if row.get("runner") != runner
                ]
                selected = result["metrics"]["selection"]["selected_variant"]
                counts = result["gate_results"]["disposition_status_counts"]
                rows.append(
                    {
                        "disposition": (
                            "retain_for_research_followup"
                            if result["conclusion"] == "diagnostic_only"
                            else "retain_as_negative_knowledge"
                        ),
                        "reason": (
                            "R652A 是固定当前成分池、R649C K7/w1.5 底座上的 153-run "
                            "diagnostic_simulation（117 outer + 36 train-fold）。12 个旧因子"
                            "变体全部保留处置；选中 "
                            f"{selected}；处置计数 {counts}；结论 {result['conclusion']}。"
                        ),
                        "research_type": "diagnostic_custom_simulation",
                        "runner": runner,
                        "runner_sha256": sha256(_project_root() / runner),
                    }
                )
                payload["schema_version"] = int(payload.get("schema_version") or 1)
                payload["generated_at"] = datetime.now().astimezone().date().isoformat()
                payload["rows"] = rows
                atomic_write_json(path, payload)
                amendment_sha = atomic_write_sidecar(path)
                return {
                    "path": str(path.relative_to(_project_root())),
                    "sha256": amendment_sha,
                    "row": rows[-1],
                    "ledger_record_id": ledger_record_id,
                }
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            time.sleep(min(30, 5 * (attempt + 1)))
    raise RuntimeError("unreachable")


def _fmt_percent(value: Any) -> str:
    return "null" if value is None else f"{float(value):+.2%}"


def _fmt_num(value: Any, digits: int = 4) -> str:
    return "null" if value is None else f"{float(value):+.{digits}f}"


def _fmt_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{float(value):+.6f}"
    return str(value)


def _md_table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend(
        "| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |"
        for row in rows
    )
    return lines


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    selected = selection["selected_variant"]
    gate = metrics["gate"]
    selected_gate = gate["per_variant"][selected]
    bh = metrics["bh_fdr"]
    lines = [
        "# R652A — 旧因子全量再利用：正向/反向 + 残差降权组合",
        "",
        "> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 规范：`docs/research-standard.md` §1.1（2026-12-09）。月度/bootstrap/time_concentrated 只作风险披露，不单独否决。",
        "> 底座：R649C 选中 R578 K7/w1.5；n_active>=7 时 EP w=1.5，否则 0；fallback EP=0。",
        f"> 选中：`{selected}`。14 gate：`{payload['research_gate_conclusion']}`。",
        "",
        "## 1. 结论摘要",
        "",
        f"- 13 个变体 × 9 outer run = **117 outer runs**；12 个候选 × F1/F2/F3 2x = **36 fold runs**；合计 **{metrics['run_count']} runs**。",
        f"- base K7/w1.5 的 9 个 outer run 与 R649C 已发布选中变体逐位一致：**{metrics['structural_checks']['base_k7_w1p5_outer_9_vs_r649c']['pass']}**；mismatches=`{metrics['structural_checks']['base_k7_w1p5_outer_9_vs_r649c']['mismatches']}`。",
        f"- base 分数数组与 R649C `score_binding` 逐窗口一致：**{all(item['exact_match'] for item in metrics['structural_checks']['base_score_digest_vs_r649c'].values())}**。",
        f"- 三折收益 Pareto 前沿：`{selection['return_pareto_frontier']}`。",
        f"- 选中三折 min excess Sharpe=`{_fmt_num(selection['selected_point']['min_excess_sharpe'])}`；三折总超额=`{_fmt_percent(selection['selected_point']['total_excess_hs300'])}`；最差折=`{selection['selected_point']['worst_fold_by_excess_hs300_annual']['label']}` / `{_fmt_percent(selection['selected_point']['worst_fold_by_excess_hs300_annual']['value'])}`。",
        f"- 选中 outer：full 2x 年化超额=`{_fmt_percent(metrics['selected_relative_metrics']['full_2x']['annualized_excess'])}`；validation=`{_fmt_percent(metrics['selected_relative_metrics']['validation_2x']['annualized_excess'])}`；recent=`{_fmt_percent(metrics['selected_relative_metrics']['recent_2x']['annualized_excess'])}`。",
        f"- 14 gate 选中变体通过 `{sum(1 for value in selected_gate['checks'].values() if value)}` / 14；BH-FDR p=`{bh['selected']['p_value']:.10f}`，q=`{bh['selected']['q_value']:.10f}`，q<=0.20=`{bh['selected']['q_le_0_20']}`（只作统计支持）。",
        f"- 12 候选处置计数：`{payload['gate_results']['disposition_status_counts']}`。",
        "",
        "## 2. Train 全窗 2x 预排序（不参与最终选择）",
        "",
        "- 排序键：年化超额降序、excess Sharpe 降序、Calmar 降序、网格顺序；仅作诊断。",
    ]
    lines.extend(
        _md_table(
            ["rank", "slot", "variant", "train excess", "excess Sharpe", "Calmar", "MDD"],
            [
                [
                    row["rank"],
                    row["slot"],
                    f"`{row['variant']}`",
                    _fmt_percent(row["train_annual_excess_hs300"]),
                    _fmt_num(row["train_excess_sharpe"]),
                    _fmt_num(row["train_calmar"]),
                    _fmt_percent(row["train_max_drawdown"]),
                ]
                for row in metrics["full_train_2x_ranking"]
            ],
        )
    )
    lines.extend(["", "## 3. 三折选参与 BH-FDR", ""])
    lines.append(
        "- 最终规则：三折收益 Pareto 前沿内 max-min excess Sharpe；平局三折总超额降序，再网格顺序。"
    )
    lines.extend(
        _md_table(
            ["rank", "slot", "variant", "min excess Sharpe", "mean excess Sharpe", "mean annual excess", "total excess", "worst MDD"],
            [
                [
                    row["rank"],
                    row["slot"],
                    f"`{row['variant']}`",
                    _fmt_num(row["min_excess_sharpe"]),
                    _fmt_num(row["mean_excess_sharpe"]),
                    _fmt_percent(row["mean_excess_hs300_annual"]),
                    _fmt_percent(row["total_excess_hs300"]),
                    _fmt_percent(row["worst_fold_max_drawdown"]),
                ]
                for row in selection["ranking_within_frontier"]
            ],
        )
    )
    lines.extend(["", "### 3.1 每候选三折数字", ""])
    lines.extend(
        _md_table(
            ["slot", "variant", "F1 excess", "F2 excess", "F3 excess", "F1 Sharpe", "F2 Sharpe", "F3 Sharpe", "Pareto"],
            [
                [
                    point["slot"],
                    f"`{point['variant']}`",
                    _fmt_percent(point["fold_excess_hs300_annual"]["f1"]),
                    _fmt_percent(point["fold_excess_hs300_annual"]["f2"]),
                    _fmt_percent(point["fold_excess_hs300_annual"]["f3"]),
                    _fmt_num(point["fold_excess_sharpe"]["f1"]),
                    _fmt_num(point["fold_excess_sharpe"]["f2"]),
                    _fmt_num(point["fold_excess_sharpe"]["f3"]),
                    point["three_fold_return_pareto_member"],
                ]
                for point in metrics["fold_points"]
            ],
        )
    )
    lines.extend(["", "### 3.2 BH-FDR（12 点、三折 pooled NW20，排除跨折协方差）", ""])
    lines.append(
        "| slot | variant | p | q | q<=0.20 |"
        "|---|---|---:|---:|:---:|"
    )
    for point in metrics["fold_points"]:
        lines.append(
            f"| {point['slot']} | `{point['variant']}` | {point['p_value']:.10f} | "
            f"{point['q_value']:.10f} | {point['bh_significant_q_le_0_20']} |"
        )
    lines.extend(["", "## 4. 12 变体 outer 主表（2x；3x/5x 见 JSON）", ""])
    lines.append(
        "> 年化绝对/超额为 R651 口径。列顺序：full/train/validation/recent 年化超额、"
        "full excess Sharpe、full MDD、validation MDD、tracking error、盈亏比、profit factor、胜率。"
    )
    lines.append(
        "| slot | variant | full excess | train excess | validation excess | recent excess | excess Sharpe | full MDD | val MDD | TE | win/loss | PF | win rate | gate | disposition |"
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|---|"
    )
    disposition_by_variant = {
        row["variant"]: row for row in metrics["dispositions"]
    }
    for row in metrics["candidate_outer_table"]:
        variant = row["variant"]
        full = row["full_2x"]
        train = row["train_2x"]
        validation = row["validation_2x"]
        recent = row["recent_2x"]
        disp = disposition_by_variant[variant]
        lines.append(
            f"| {row['slot']} | `{variant}` | {_fmt_percent(full['annualized_excess'])} | "
            f"{_fmt_percent(train['annualized_excess'])} | {_fmt_percent(validation['annualized_excess'])} | "
            f"{_fmt_percent(recent['annualized_excess'])} | {_fmt_num(full['excess_sharpe'])} | "
            f"{_fmt_percent(full['max_drawdown'])} | {_fmt_percent(validation['max_drawdown'])} | "
            f"{_fmt_percent(full['tracking_error'])} | {_fmt_num(full['avg_win_loss_ratio'], 3)} | "
            f"{_fmt_num(full['profit_factor'], 3)} | {_fmt_percent(full['win_rate'])} | "
            f"{disp['gate_pass']} | `{disp['status']}` |"
        )
    lines.extend(["", "### 4.1 成本梯度（full 2x/3x/5x）", ""])
    lines.extend(
        _md_table(
            ["slot", "variant", "2x excess", "3x excess", "5x excess", "2x return", "3x return", "5x return", "3x-2x excess", "5x-2x excess"],
            [
                [
                    row["slot"],
                    f"`{row['variant']}`",
                    _fmt_percent(row["full_2x"]["annualized_excess"]),
                    _fmt_percent(row["full_3x"]["annualized_excess"]),
                    _fmt_percent(row["full_5x"]["annualized_excess"]),
                    _fmt_percent(row["full_2x"]["annualized_return"]),
                    _fmt_percent(row["full_3x"]["annualized_return"]),
                    _fmt_percent(row["full_5x"]["annualized_return"]),
                    _fmt_percent(float(row["full_3x"]["annualized_excess"]) - float(row["full_2x"]["annualized_excess"])),
                    _fmt_percent(float(row["full_5x"]["annualized_excess"]) - float(row["full_2x"]["annualized_excess"])),
                ]
                for row in metrics["candidate_outer_table"]
            ],
        )
    )
    lines.extend(["", "## 5. R651 风格风险收益排序", ""])
    lines.extend(
        _md_table(
            ["rank", "slot", "variant", "full excess", "excess Sharpe", "Sortino", "Calmar", "MDD", "TE", "win/loss", "PF", "win rate"],
            [
                [
                    row["rank"],
                    row["slot"],
                    f"`{row['variant']}`",
                    _fmt_percent(row["full_2x_annualized_excess"]),
                    _fmt_num(row["full_2x_excess_sharpe"]),
                    _fmt_num(row["full_2x_sortino"]),
                    _fmt_num(row["full_2x_calmar"]),
                    _fmt_percent(row["full_2x_max_drawdown"]),
                    _fmt_percent(row["full_2x_tracking_error"]),
                    _fmt_num(row["full_2x_avg_win_loss_ratio"], 3),
                    _fmt_num(row["full_2x_profit_factor"], 3),
                    _fmt_percent(row["full_2x_win_rate"]),
                ]
                for row in metrics["risk_reward"]["ranking"]["rows"]
            ],
        )
    )
    lines.extend(["", "### 5.1 incremental.portfolio_gate 默认容差诊断", ""])
    lines.append("- 容差：return 1pp、Sharpe 0.05、MDD 2pp；相对底座与 R630 static13 各一份，均只诊断、不否决。")
    lines.extend(
        _md_table(
            ["slot", "variant", "vs base pass", "vs static pass", "full Δreturn", "recent Δreturn"],
            [
                [
                    row["slot"],
                    f"`{row['variant']}`",
                    metrics["risk_reward"]["portfolio_gate_vs_base_k7"][row["variant"]]["pass"],
                    metrics["risk_reward"]["portfolio_gate_vs_static13"][row["variant"]]["pass"],
                    _fmt_percent(metrics["risk_reward"]["portfolio_gate_vs_base_k7"][row["variant"]]["deltas"]["full_2x_annual_return"]),
                    _fmt_percent(metrics["risk_reward"]["portfolio_gate_vs_base_k7"][row["variant"]]["deltas"]["recent_2x_total_return"]),
                ]
                for row in metrics["candidate_outer_table"]
            ],
        )
    )
    lines.extend(["", "## 6. 14 gate 历史对照", ""])
    lines.append(
        f"- 选中 `{selected}` 通过 `{sum(1 for value in selected_gate['checks'].values() if value)}` / 14；"
        f"全部 {gate['variant_count']} 个变体通过 `{gate['pass_count']}` 个。"
    )
    lines.extend(
        _md_table(
            ["gate", "value", "threshold", "pass", "gap"],
            [
                [
                    row["check"],
                    row.get("display", _fmt_value(row.get("value"))),
                    _fmt_value(row.get("threshold")),
                    row["pass"],
                    row.get("gap"),
                ]
                for row in selected_gate["table"]
            ],
        )
    )
    lines.extend(["", "## 7. 全部 12 变体处置", ""])
    lines.extend(
        _md_table(
            ["slot", "variant", "factor", "direction", "mode", "w", "status", "gate", "pg base", "pg static", "reason"],
            [
                [
                    row["slot"],
                    f"`{row['variant']}`",
                    f"`{row['factor_id']}`",
                    row["direction"],
                    row["mode"],
                    row["weight"],
                    f"`{row['status']}`",
                    row["gate_pass"],
                    row["portfolio_gate_vs_base_pass"],
                    row["portfolio_gate_vs_static13_pass"],
                    row["reason"],
                ]
                for row in metrics["dispositions"]
            ],
        )
    )
    lines.extend(["", "## 8. 负向 quality_value_defensive 结果", ""])
    lines.append(
        "R632B 原声明 high，但 raw train IC=`-0.013844`、full IC=`-0.008049`；"
        "本轮按冻结 amendment 以 `direction=low` 表达反向 alpha，权重 0.25 均为非负暴露预算。"
    )
    lines.extend(
        _md_table(
            ["slot", "variant", "mode", "train excess", "full excess", "validation excess", "recent excess", "excess Sharpe", "status"],
            [
                [
                    row["slot"],
                    f"`{row['variant']}`",
                    row["mode"],
                    _fmt_percent(row["train_2x_annualized_excess"]),
                    _fmt_percent(row["full_2x_annualized_excess"]),
                    _fmt_percent(row["validation_2x_annualized_excess"]),
                    _fmt_percent(row["recent_2x_annualized_excess"]),
                    _fmt_num(row["full_2x_excess_sharpe"]),
                    f"`{row['status']}`",
                ]
                for row in metrics["quality_value_reverse_result"]["rows"]
            ],
        )
    )
    lines.extend(["", "## 9. 结构与来源绑定", ""])
    lines.append(
        f"- base 9 outer vs R649C：`{metrics['structural_checks']['base_k7_w1p5_outer_9_vs_r649c']['pass']}`；"
        f"base score digest vs R649C：`{all(item['exact_match'] for item in metrics['structural_checks']['base_score_digest_vs_r649c'].values())}`。"
    )
    lines.append(
        f"- base K7 contraction vs R630 conditional：`{metrics['structural_checks']['base_k7_contraction_vs_r630_conditional']['exact_float_equal']}`；"
        f"fallback pure core：`{metrics['structural_checks']['base_fallback_equivalence']['exact_float_equal']}`。"
    )
    lines.append(
        f"- prepared matrix windows：`{list(metrics['prepared_matrix_binding'].keys())}`；"
        f"runtime code sha256：`{metrics['runtime_code_binding']['code_sha256']}`。"
    )
    lines.append(
        f"- R630/R632B/R634A/R649C/R650A/R651 结果哈希：`{metrics['metrics_source_note'] if 'metrics_source_note' in metrics else '见 JSON source_artifact_binding'}`。"
    )
    lines.extend(["", "## 10. 已知限制与负知识", ""])
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines.append("")
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines.extend(
        [
            "",
            f"- 生成时间：`{payload['generated_at']}`。",
            "- 本文件、result JSON 与 preregistration 均进入 ResearchLedger；`active_version=null`，不生成订单或纸面目标。",
        ]
    )
    return "\n".join(lines) + "\n"


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R652A",
        "round": "R652A",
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
        "future_retry_name_if_needed": "R652A",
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
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        print(json.dumps(design_check(_project_root()), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration(_project_root())
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(_project_root())),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.preflight:
        print(json.dumps(preflight(_project_root()), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R652A result already exists; refusing overwrite")
    try:
        payload = run_study(_project_root())
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R652A failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R652A",
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "classification_amendment": payload["classification_amendment"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "selected_variant": payload["metrics"]["selection"]["selected_variant"],
                "return_pareto_frontier": payload["metrics"]["selection"]["return_pareto_frontier"],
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
                "base_structural_check": payload["gate_results"]["base_structural_check"],
                "disposition_status_counts": payload["gate_results"]["disposition_status_counts"],
                "selected_outer": payload["metrics"]["selected_relative_metrics"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
