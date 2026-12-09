#!/usr/bin/env python3
"""R650A: EP 相对股息率的正交化检验（增量信息还是重复价值暴露）。

纯历史 diagnostic_simulation。机制完全冻结为 R645 的 K=6、w_max=1.5、
收缩期 w=0、fallback w=0，只替换注入因子列。三个变体：
  A) EP_control             = uf_ep_roe_pb directional rank percentile
  B) EP_residual            = daily OLS(rank(EP) ~ rank(dividend_yield)+intercept)
                              残差再逐日 rank percentile
  C) dividend_yield_reinforced = ext_alt_hs300_dividend_yield 核心 rank percentile

3 变体 × 9 run = 27 run。train-only 选择，validation 确认，recent/full 披露。
A 变体必须与 R645 K6/w1.5 已发布 9 run 逐位一致。收益优先、风险需有补偿；
月度/季节集中度/bootstrap 正收益概率只作风险披露，不作单独否决。负 IC 因子
可在后续预注册中反向/降权/残差/状态化再利用，本轮不生成订单或 active version。

规范依据：docs/research-standard.md 第 1.1 节（2026-12-09 起）。

R650A 修正：R650 预注册因 score_diagnostics 的 1e-16 级 Polars 聚合
非确定性而被 preflight 拒绝；R650A 只对诊断浮点做 12 位稳定化并改为容差比较，
残差算法、数据、窗口、变体、选参和 14 gate 均不变。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import inspect
import json
import os
import statistics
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

ROOT = Path(__file__).resolve().parents[1]
from app.backtest import stats_v2  # noqa: E402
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


@lru_cache(maxsize=None)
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


@lru_cache(maxsize=None)
def _r644() -> Any:
    return _load_module("research_r644_bk6_confirmation")


@lru_cache(maxsize=None)
def _r643b() -> Any:
    return _load_module("research_r643b_state_conditioned_ep_weight")


@lru_cache(maxsize=None)
def _r636() -> Any:
    return _load_module("research_r636_conditional_extension_interaction")


@lru_cache(maxsize=1)
def _bind_r644() -> Any:
    """Bind R644 primitives to R650A constants and injection semantics."""
    module = _r644()
    module._constants = _constants
    module._weight_expr_for_variant = _weight_expr_for_variant
    module._conditional_panel = _conditional_panel
    return module


RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r650a_ep_dividend_orthogonalization_preregistration.json"
)


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r650a_ep_dividend_orthogonalization_result.json",
        "markdown": research / "r650a_ep_dividend_orthogonalization_result.md",
        "attempt": research / "r650a_attempt1_failure.json",
        "kline": ROOT / "data" / "kline_daily_enriched",
        "v3": ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "catalog_latest": ROOT / "data" / "factor_research" / "catalog" / "latest.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": ROOT / "scripts" / "research_r632b_untested_factor_screen.py",
        "r634a_prereg": research / "r634a_core_orthogonality_screen_preregistration.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r634a_markdown": research / "r634a_core_orthogonality_screen_result.md",
        "r634a_runner": ROOT / "scripts" / "research_r634a_core_orthogonality_screen.py",
        "r636_prereg": research / "r636_conditional_extension_interaction_preregistration.json",
        "r636_result": research / "r636_conditional_extension_interaction_result.json",
        "r636_markdown": research / "r636_conditional_extension_interaction_result.md",
        "r636_runner": ROOT / "scripts" / "research_r636_conditional_extension_interaction.py",
        "r643b_prereg": research / "r643b_state_conditioned_ep_weight_preregistration.json",
        "r643b_result": research / "r643b_state_conditioned_ep_weight_result.json",
        "r643b_markdown": research / "r643b_state_conditioned_ep_weight_result.md",
        "r643b_runner": ROOT / "scripts" / "research_r643b_state_conditioned_ep_weight.py",
        "r644_prereg": research / "r644_bk6_confirmation_preregistration.json",
        "r644_result": research / "r644_bk6_confirmation_result.json",
        "r644_markdown": research / "r644_bk6_confirmation_result.md",
        "r644_runner": ROOT / "scripts" / "research_r644_bk6_confirmation.py",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_markdown": research / "r645_ep_injection_boundary_result.md",
        "r645_runner": ROOT / "scripts" / "research_r645_ep_injection_boundary.py",
        "r648b_prereg": research / "r648b_value_factor_generalization_preregistration.json",
        "r648b_result": research / "r648b_value_factor_generalization_result.json",
        "r648b_markdown": research / "r648b_value_factor_generalization_result.md",
        "r648b_runner": ROOT / "scripts" / "research_r648b_value_factor_generalization.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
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


def _variant_grid() -> tuple[dict[str, Any], ...]:
    return (
        {
            "variant": "conditional_state_ep_control_b_k6_w1p5",
            "factor_key": "ep",
            "factor_id": "uf_ep_roe_pb",
            "scheme": "B",
            "K": 6,
            "w_max": 1.5,
            "contraction_w": 0.0,
        },
        {
            "variant": "conditional_state_ep_residual_b_k6_w1p5",
            "factor_key": "ep_residual",
            "factor_id": "r650_ep_residual",
            "scheme": "B",
            "K": 6,
            "w_max": 1.5,
            "contraction_w": 0.0,
        },
        {
            "variant": "conditional_state_dividend_yield_reinforced_b_k6_w1p5",
            "factor_key": "dividend_yield",
            "factor_id": "ext_alt_hs300_dividend_yield",
            "scheme": "B",
            "K": 6,
            "w_max": 1.5,
            "contraction_w": 0.0,
        },
    )


def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    return {
        "research_id": "R650A",
        "runner": "scripts/research_r650a_ep_dividend_orthogonalization.py",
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
        "grid_variants": variants,
        "variants": variants,
        "score_fields": {
            row["variant"]: f"r650_{row['variant']}_score" for row in grid
        },
        "weight_params": {
            row["variant"]: {
                "scheme": row["scheme"],
                "K": row["K"],
                "w_max": row["w_max"],
                "contraction_w": row["contraction_w"],
            }
            for row in grid
        },
        "factor_by_variant": {row["variant"]: row["factor_key"] for row in grid},
        "factor_ids": {
            "ep": "uf_ep_roe_pb",
            "dividend_yield": "ext_alt_hs300_dividend_yield",
            "ep_residual": "r650_ep_residual",
        },
        "factor_labels": {
            "ep": "EP_control",
            "ep_residual": "EP_residual",
            "dividend_yield": "dividend_yield_reinforced",
        },
        "structural_b_k6_variant": "conditional_state_ep_control_b_k6_w1p5",
        "control_variant": "static13_control",
        "min_active_factors": 2,
        "support_threshold": 0.5,
        "ep_factor_id": "uf_ep_roe_pb",
        "dividend_factor_id": "ext_alt_hs300_dividend_yield",
        "ep_custom_file_sha256": "bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19",
        "ep_definition_fingerprint": "sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e",
        "dividend_definition_fingerprint": "sha256:5d59b3a9ef5380c4065e182162ee538bf738c085e31cae3ae4894b5ca634c283",
        "catalog_snapshot_id": "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83",
        "catalog_snapshot_sha256": "e60d0533fbab643a7f75af55439012c12d91337b753098416f35e8913cfdc3f1",
        "catalog_latest_sha256": "aa910594cbbc98cc1d3328610e7011e4d0f573020f5dda328fd611690a5c9e0f",
        "expected_r630_result_sha256": "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b",
        "expected_r632b_result_sha256": "2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a",
        "expected_r634a_result_sha256": "c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056",
        "expected_r636_result_sha256": "e265bde8ab1899d8f006724436ca2e64c64af958c4cb149ab9e2419136cf5797",
        "expected_r643b_result_sha256": "c25ff2e37375c49d48d80b9869e095ae4b4c15a8457a3e34e899d42674a6038a",
        "expected_r644_result_sha256": "0752d8959d280c708020305772a32b9a81026c9a3366016e7de880e09907beca",
        "expected_r645_result_sha256": "baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e",
        "expected_r648b_result_sha256": "17bd1b367adda2fec4fd5f33150ded79a0fd06c8893f545e74cc9be376c12a84",
        "expected_confirmed_pairs_sha256": "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c",
        "r632b_ep_dividend_mean_corr": 0.709564,
        "r632b_ep_dividend_n_dates": 1093,
        "r632b_ep_dividend_top_factor": "ext_alt_hs300_dividend_yield",
        "residual_min_cross_section": 30,
        "residual_orthogonality_tolerance": 1e-8,
        "residual_mean_zero_tolerance": 1e-10,
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        "bootstrap_seeds": {"train_2x": 65001, "validation_2x": 65002, "recent_2x": 65004, "full_2x": 65005},
        "mechanism_thresholds": {
            "incremental_validation_delta_min": 0.01,
            "incremental_max_core_corr_max": 0.50,
            "incremental_validation_noise_floor": -0.02,
            "duplicate_abs_validation_delta_max": 0.01,
            "duplicate_abs_full_delta_max": 0.01,
            "duplicate_strategy_corr_min": 0.80,
        },
        "negative_weight_priority_ids": (
            "uf_factor_agreement",
            "uf_solvency_buffer",
            "cf_fundamental_safety_cash",
            "uf_intraday_risk_share",
            "cf_industry_lowrisk_quality",
            "cf_liquidity_structure",
            "uf_low_amount_20",
            "uf_low_turnover",
            "cf_volume_price_structure",
            "cf_industry_cash_quality",
            "cf_medium_term_trend",
            "cf_price_position",
        ),
        "high_correlation_cluster_note": (
            "uf_low_vol_60 / uf_low_vol / cf_tail_risk_low 与核心 "
            "ext_alt_hs300_idio_vol_60d_low/20d_low 的相关约 0.82-0.94；"
            "任何反向或增量检验前必须先对核心低波暴露残差化/降权，不能把重复暴露当独立 alpha。"
        ),
    }


def _run_matrix_document() -> list[dict[str, str]]:
    c = _constants()
    rows = [
        {"variant": variant, "window": window, "cost": cost}
        for variant in c["variants"]
        for window, costs in c["costs"].items()
        for cost in costs
    ]
    if len(rows) != 27:
        raise RuntimeError(f"R650A run matrix must have 27 rows, got {len(rows)}")
    return rows


def _residual_algorithm_document() -> dict[str, Any]:
    c = _constants()
    return {
        "name": "r650_two_step_ep_dividend_orthogonalization",
        "version": 1,
        "step_1_rank": (
            "daily direction-adjusted percentile rank: "
            "(rank_average - 1) / max(n_non_null - 1, 1), clipped [0,1]; "
            "EP direction high; dividend_yield direction high; MIN_CROSS_SECTION=30"
        ),
        "step_2_ols": (
            "per date, OLS rank_ep = intercept + beta * rank_dividend + residual; "
            f"minimum paired cross-section = {c['residual_min_cross_section']}"
        ),
        "step_3_residual_rank": (
            "residual is again converted with the same daily percentile rank "
            "formula, direction high (EP orientation retained)"
        ),
        "forbidden": [
            "no train_sign re-orientation",
            "no residual sign flip after observing returns",
            "no use of forward returns in residualization",
            "no pooled/time-series OLS; daily cross-sectional only",
        ],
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
            inspect.getsource(_residualize_ep_against_dividend),
        ]
    )


def residual_algorithm_code_sha256() -> str:
    return hashlib.sha256(_residual_algorithm_source().encode("utf-8")).hexdigest()


def _daily_corr_summary(
    frame: pl.DataFrame, left: str, right: str
) -> dict[str, Any]:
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
        .agg(
            pl.len().alias("n"),
            pl.corr("_left", "_right").alias("correlation"),
        )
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
        "mean_abs": (
            float(daily["correlation"].abs().mean()) if daily.height else None
        ),
        "max_abs": (
            float(daily["correlation"].abs().max()) if daily.height else None
        ),
        "pooled": pooled,
    }


def _corr_by_window(
    frame: pl.DataFrame, left: str, right: str
) -> dict[str, Any]:
    c = _constants()
    out: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        rows = frame.filter(
            (pl.col("date") >= start) & (pl.col("date") <= end)
        )
        out[window] = _daily_corr_summary(rows, left, right)
    return out


def _residual_rank_percentile_expr(column: str) -> pl.Expr:
    """固定第二步：残差以 EP high 方向再做逐日 rank percentile。"""
    return _bind_r644()._r635()._directional_percentile_expr(
        column, "high"
    ).cast(pl.Float64)


def _round_diagnostics(value: Any, digits: int = 12) -> Any:
    """稳定化纯诊断浮点，避免 Polars 聚合顺序导致 1e-16 级差异。"""
    if isinstance(value, dict):
        return {key: _round_diagnostics(item, digits) for key, item in value.items()}
    if isinstance(value, list):
        return [_round_diagnostics(item, digits) for item in value]
    if isinstance(value, tuple):
        return tuple(_round_diagnostics(item, digits) for item in value)
    if isinstance(value, float):
        return round(value, digits)
    return value


def _residualize_ep_against_dividend(
    rank_frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """固定两步顺序：rank -> daily cross-sectional OLS residual -> rank。

    不使用 forward return、不做 pooled OLS、不按 train_sign 重新定向。
    """
    c = _constants()
    ep = pl.col("_r650_rank_ep")
    dividend = pl.col("_r650_rank_dividend_yield")
    paired = rank_frame.select(
        "date", ep.alias("_ep"), dividend.alias("_dividend")
    ).filter(
        pl.col("_ep").is_not_null()
        & pl.col("_dividend").is_not_null()
        & pl.col("_ep").is_finite()
        & pl.col("_dividend").is_finite()
    )
    ols = (
        paired.group_by("date")
        .agg(
            pl.len().alias("_ols_n"),
            pl.mean("_ep").alias("_ols_mean_ep"),
            pl.mean("_dividend").alias("_ols_mean_dividend"),
            pl.cov("_ep", "_dividend").alias("_ols_cov"),
            pl.var("_dividend").alias("_ols_var_dividend"),
            pl.corr("_ep", "_dividend").alias("_ols_corr"),
        )
        .filter(pl.col("_ols_n") >= c["residual_min_cross_section"])
        .with_columns(
            pl.when(pl.col("_ols_var_dividend") > 0.0)
            .then(pl.col("_ols_cov") / pl.col("_ols_var_dividend"))
            .otherwise(None)
            .alias("_ols_beta")
        )
        .with_columns(
            (
                pl.col("_ols_mean_ep")
                - pl.col("_ols_beta") * pl.col("_ols_mean_dividend")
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
            & ep.is_not_null()
            & dividend.is_not_null()
        )
        .then(ep - pl.col("_ols_intercept") - pl.col("_ols_beta") * dividend)
        .otherwise(None)
        .alias("_r650_ep_residual_raw")
    )
    rank_frame = rank_frame.with_columns(
        _residual_rank_percentile_expr("_r650_ep_residual_raw").alias(
            "_r650_rank_ep_residual"
        )
    )
    residual_stats = (
        rank_frame.select("date", "_r650_ep_residual_raw")
        .filter(pl.col("_r650_ep_residual_raw").is_not_null())
        .group_by("date")
        .agg(
            pl.len().alias("_residual_n"),
            pl.mean("_r650_ep_residual_raw").alias("_residual_mean"),
            pl.std("_r650_ep_residual_raw").alias("_residual_std"),
        )
    )
    rank_frame = rank_frame.join(residual_stats, on="date", how="left")

    def ols_window_summary(window: str) -> dict[str, Any]:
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

    diagnostics = {
        "algorithm_document": _residual_algorithm_document(),
        "algorithm_code_sha256": residual_algorithm_code_sha256(),
        "ols_by_window": {
            window: ols_window_summary(window) for window in c["windows"]
        },
        "residual_raw_vs_ep_rank": _corr_by_window(
            rank_frame, "_r650_ep_residual_raw", "_r650_rank_ep"
        ),
        "residual_raw_vs_dividend_rank": _corr_by_window(
            rank_frame,
            "_r650_ep_residual_raw",
            "_r650_rank_dividend_yield",
        ),
        "residual_rank_vs_ep_rank": _corr_by_window(
            rank_frame, "_r650_rank_ep_residual", "_r650_rank_ep"
        ),
        "residual_rank_vs_dividend_rank": _corr_by_window(
            rank_frame,
            "_r650_rank_ep_residual",
            "_r650_rank_dividend_yield",
        ),
        "ep_rank_vs_dividend_rank": _corr_by_window(
            rank_frame, "_r650_rank_ep", "_r650_rank_dividend_yield"
        ),
        "residual_rank_coverage": {
            window: {
                "rows": int(
                    rank_frame.filter(
                        (pl.col("date") >= start) & (pl.col("date") <= end)
                    ).height
                ),
                "non_null": int(
                    rank_frame.filter(
                        (pl.col("date") >= start) & (pl.col("date") <= end)
                    )["_r650_rank_ep_residual"].is_not_null().sum()
                ),
            }
            for window, (start, end) in c["windows"].items()
        },
        "checks": {
            "raw_residual_orthogonal_to_dividend": {
                window: (
                    summary["max_abs"] is not None
                    and summary["max_abs"]
                    <= c["residual_orthogonality_tolerance"]
                )
                for window, summary in _corr_by_window(
                    rank_frame,
                    "_r650_ep_residual_raw",
                    "_r650_rank_dividend_yield",
                ).items()
            },
            "raw_residual_daily_mean_zero": {
                window: (
                    ols_window_summary(window).get("residual_mean_abs_max")
                    is not None
                    and ols_window_summary(window)["residual_mean_abs_max"]
                    <= c["residual_mean_zero_tolerance"]
                )
                for window in c["windows"]
            },
        },
        "semantics": {
            "direction": "EP high; dividend high; residual high",
            "train_sign_used": False,
            "forward_return_used": False,
            "pooled_ols_used": False,
            "order": ["daily_rank", "daily_ols_residual", "daily_rank"],
        },
    }
    return rank_frame, diagnostics


def _weight_expr_for_variant(
    variant: str, fallback: pl.Expr, n_active_f: pl.Expr
) -> pl.Expr:
    """B 阈值开关：宽开时 w_max，收缩期 contraction_w，fallback 恒 0。"""
    c = _constants()
    params = c["weight_params"][variant]
    k = int(params["K"])
    w_max = float(params["w_max"])
    contraction_w = float(params["contraction_w"])
    wide_open = n_active_f >= float(k)
    if contraction_w == 0.0:
        contraction = pl.lit(0.0)
    else:
        contraction = pl.lit(contraction_w)
    return pl.when(fallback).then(0.0).otherwise(
        pl.when(wide_open).then(w_max).otherwise(contraction)
    )

def _conditional_panel(
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
    universe: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """构造 13 核心 rank 与 EP/EP残差/股息率三个 K6/w1.5 阈值注入变体。"""
    c = _constants()
    r644 = _bind_r644()
    r578 = r644._r578()
    rank_column_by_key = {
        "ep": "_r650_rank_ep",
        "ep_residual": "_r650_rank_ep_residual",
        "dividend_yield": "_r650_rank_dividend_yield",
    }
    rank_frame, core_diag = r644._r635()._core_rank_frame(panel, candidate_panel)
    expected = panel.select("symbol", "date").sort(["date", "symbol"])
    if not rank_frame.select("symbol", "date").sort(["date", "symbol"]).equals(expected):
        raise RuntimeError("core rank frame symbol/date axis mismatch")

    r632 = r644._r632b()
    r632._ensure_runtime_registry()
    work, work_evidence = r632.build_work_panel(
        list(universe["selected_symbols"]), cutoff=c["end"]
    )
    work_keys = work.select("symbol", "date").unique()
    if work_keys.height != work.height:
        raise RuntimeError("R632B work panel has duplicate symbol/date rows")
    if c["ep_factor_id"] not in work.columns:
        raise RuntimeError("R632B work panel missing uf_ep_roe_pb")
    rank_frame = rank_frame.join(
        work.select(["symbol", "date", c["ep_factor_id"]]),
        on=["symbol", "date"],
        how="left",
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("EP join changed panel row count")
    rank_frame = rank_frame.with_columns(
        r644._r635()
        ._directional_percentile_expr(c["ep_factor_id"], "high")
        .cast(pl.Float64)
        .alias("_r650_rank_ep"),
        pl.col(f"_r635_core_rank_{c['dividend_factor_id']}")
        .cast(pl.Float64)
        .alias("_r650_rank_dividend_yield"),
    )
    rank_frame, residual_diagnostics = _residualize_ep_against_dividend(rank_frame)

    pairs = r578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = r578.confirmed_pair_hash(pairs)
    if pair_hash != c["expected_confirmed_pairs_sha256"]:
        raise RuntimeError(f"confirmed pair hash changed: {pair_hash}")
    macro_frame = r578._load_macro_frame(ROOT)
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
        (numerator / denominator * 100.0).alias("_r650_r578_score_recomputed")
    )

    comparison = (
        rank_frame.select("symbol", "date", "_r650_r578_score_recomputed")
        .join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="full",
            coalesce=True,
        )
    )
    score_null_mismatch = comparison.filter(
        pl.col("_r650_r578_score_recomputed").is_null()
        != pl.col("score").is_null()
    ).height
    score_max_abs_diff = float(
        comparison.select(
            (
                pl.col("_r650_r578_score_recomputed") - pl.col("score")
            ).abs().max()
        ).item()
        or 0.0
    )
    if score_null_mismatch or score_max_abs_diff > 1e-9:
        raise RuntimeError(
            "R578 conditional score reconstruction mismatch: "
            f"null={score_null_mismatch}, max_abs={score_max_abs_diff}"
        )

    n_active_f = pl.col("_n_active").cast(pl.Float64)

    field_by_variant: dict[str, str] = {}
    for variant in c["variants"]:
        field = c["score_fields"][variant]
        factor_key = c["factor_by_variant"][variant]
        rank_col = pl.col(rank_column_by_key[factor_key])
        nonnull = rank_col.is_not_null()
        w_expr = _weight_expr_for_variant(variant, fallback, n_active_f)
        expression = (
            (numerator + w_expr * pl.when(nonnull).then(rank_col).otherwise(0.0))
            / (denominator + w_expr * pl.when(nonnull).then(1.0).otherwise(0.0))
            * 100.0
        )
        field_by_variant[variant] = field
        rank_frame = rank_frame.with_columns(
            w_expr.alias(f"_w_t_{variant}"),
            expression.alias(field),
        )

    exit_checks: dict[str, Any] = {}
    for variant in c["variants"]:
        field = field_by_variant[variant]
        exit_rows = rank_frame.filter(pl.col("_n_active") < 6)
        exit_comparison = exit_rows.select("symbol", "date", field).join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="inner",
        )
        if exit_comparison.height != exit_rows.height:
            raise RuntimeError(
                f"R650A {variant} B_K6 exit-period join row count "
                f"{exit_comparison.height} != {exit_rows.height}"
            )
        null_mismatch = exit_comparison.filter(
            pl.col(field).is_null() != pl.col("score").is_null()
        ).height
        max_abs_diff = float(
            exit_comparison.select(
                (pl.col(field) - pl.col("score")).abs().max()
            ).item()
            or 0.0
        )
        exit_checks[variant] = {
            "rows": int(exit_comparison.height),
            "null_mismatch_rows": int(null_mismatch),
            "max_abs_difference_vs_r630_score": max_abs_diff,
            "exact_float_equal": bool(
                null_mismatch == 0 and max_abs_diff == 0.0
            ),
        }
    ep_exit_check = exit_checks[c["structural_b_k6_variant"]]
    if not ep_exit_check["exact_float_equal"]:
        raise RuntimeError(
            "R650A EP_control n_active<6 vs R630 conditional mismatch: "
            f"{ep_exit_check}"
        )

    out = (
        rank_frame.select(
            "symbol",
            "date",
            "_n_active",
            fallback.alias("_fallback"),
            "_r650_rank_ep",
            "_r650_rank_ep_residual",
            "_r650_rank_dividend_yield",
            "_r650_ep_residual_raw",
            *[field_by_variant[variant] for variant in c["variants"]],
        )
        .join(
            panel.select(
                "symbol", "date", "score", "core_score", "active_factor_count"
            ),
            on=["symbol", "date"],
            how="left",
        )
    )
    if out.height != panel.height:
        raise RuntimeError("conditional panel row count mismatch")

    def coverage(field: str) -> dict[str, Any]:
        full = out.filter(
            (pl.col("date") >= c["start"]) & (pl.col("date") <= c["end"])
        )
        non_null = int(full[field].is_not_null().sum())
        return {
            "full_rows": int(full.height),
            "non_null_rows": non_null,
            "non_null_ratio": (
                round(non_null / full.height, 10) if full.height else None
            ),
            "min": float(full[field].min()) if non_null else None,
            "max": float(full[field].max()) if non_null else None,
        }

    fallback_by_window: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        rows = out.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        count = int(rows["_fallback"].sum())
        fallback_by_window[window] = {
            "rows": int(rows.height),
            "fallback_rows": count,
            "fallback_share": round(count / rows.height, 10) if rows.height else None,
            "min_active_factor": int(rows["_n_active"].min()) if rows.height else None,
            "max_active_factor": int(rows["_n_active"].max()) if rows.height else None,
        }

    val_start, val_end = c["windows"]["validation"]
    val_rows = out.filter(
        (pl.col("date") >= val_start) & (pl.col("date") <= val_end)
    )
    validation_active_distribution = (
        val_rows.group_by("_n_active").len().sort("_n_active").to_dicts()
    )
    factor_mean_weight_by_window: dict[str, Any] = {}
    factor_active_share_by_window: dict[str, Any] = {}
    factor_effective_share_by_window: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        rows = rank_frame.filter(
            (pl.col("date") >= start) & (pl.col("date") <= end)
        )
        factor_mean_weight_by_window[window] = {
            variant: round(float(rows[f"_w_t_{variant}"].mean()), 10)
            for variant in c["variants"]
        }
        factor_active_share_by_window[window] = {
            variant: (
                round(float((rows[f"_w_t_{variant}"] > 0.0).sum()) / rows.height, 10)
                if rows.height
                else None
            )
            for variant in c["variants"]
        }
        factor_effective_share_by_window[window] = {
            variant: (
                round(
                    float(
                        (
                            (rows[f"_w_t_{variant}"] > 0.0)
                            & rows[
                                rank_column_by_key[c["factor_by_variant"][variant]]
                            ].is_not_null()
                        ).sum()
                    )
                    / rows.height,
                    10,
                )
                if rows.height
                else None
            )
            for variant in c["variants"]
        }

    core_sum_all = pl.sum_horizontal(
        [
            pl.when(pl.col(column).is_not_null())
            .then(pl.col(column))
            .otherwise(0.0)
            for column in core_cols
        ]
    )
    core_count_all = pl.sum_horizontal(
        [
            pl.when(pl.col(column).is_not_null()).then(1.0).otherwise(0.0)
            for column in core_cols
        ]
    )
    fallback_equivalence: dict[str, Any] = {}
    for variant in c["variants"]:
        field = field_by_variant[variant]
        fallback_formula = core_sum_all / core_count_all * 100.0
        rows = rank_frame.with_columns(
            fallback_formula.alias("_fallback_formula")
        ).filter(fallback)
        diff = float(
            rows.select(
                (pl.col(field) - pl.col("_fallback_formula")).abs().max()
            ).item()
            or 0.0
        )
        fallback_equivalence[variant] = {
            "fallback_rows": int(rows.height),
            "max_abs_difference_vs_pure_core": diff,
        }

    injection_core_correlation: dict[str, Any] = {}
    full_rank_frame = rank_frame.filter(
        (pl.col("date") >= c["start"]) & (pl.col("date") <= c["end"])
    )
    for factor_key, column in rank_column_by_key.items():
        rows = []
        for factor_id in factor_ids:
            summary = _daily_corr_summary(
                full_rank_frame,
                column,
                f"_r635_core_rank_{factor_id}",
            )
            rows.append(
                {
                    "factor_id": factor_id,
                    "direction": r578.FACTOR_DIRECTIONS[factor_id],
                    "mean_signed_corr": summary["mean"],
                    "mean_abs_daily_corr": summary["mean_abs"],
                    "max_abs_daily_corr": summary["max_abs"],
                    "pooled_corr": summary["pooled"],
                    "n_dates": summary["n_dates"],
                    "abs_mean_signed_corr": (
                        abs(summary["mean"]) if summary["mean"] is not None else None
                    ),
                }
            )
        rows = sorted(
            rows,
            key=lambda row: (
                -(
                    float(row["abs_mean_signed_corr"])
                    if row["abs_mean_signed_corr"] is not None
                    else -1.0
                ),
                row["factor_id"],
            ),
        )
        injection_core_correlation[factor_key] = {
            "method": "mean_daily_cross_sectional_pearson_rank_corr",
            "n_core_factors_compared": len(rows),
            "max_abs_mean_signed": rows[0]["abs_mean_signed_corr"],
            "top_factor": rows[0]["factor_id"],
            "top": rows[:5],
            "all": rows,
        }

    active_distribution = (
        out.group_by("_n_active").len().sort("_n_active").to_dicts()
    )
    work_evidence = {
        key: value for key, value in work_evidence.items() if key != "build_seconds"
    }
    weight_functions = {}
    for variant in c["variants"]:
        params = c["weight_params"][variant]
        weight_functions[variant] = (
            f"w_t={params['w_max']} if n_active>={params['K']} else "
            f"{params['contraction_w']}; fallback w_t=0"
        )

    ep_div_full = residual_diagnostics["ep_rank_vs_dividend_rank"]["full"]
    expected_corr = float(c["r632b_ep_dividend_mean_corr"])
    observed_corr = ep_div_full["mean"]
    if observed_corr is None or abs(float(observed_corr) - expected_corr) > 0.001:
        raise RuntimeError(
            "R650A live EP/dividend rank correlation diverges from R632B: "
            f"observed={observed_corr}, expected={expected_corr}"
        )

    diagnostics = {
        "core_reconstruction": core_diag,
        "r578_score_reconstruction": {
            "rows": int(comparison.height),
            "null_mismatch_rows": int(score_null_mismatch),
            "max_abs_difference_vs_r630_score": score_max_abs_diff,
            "exact_float_equal": score_max_abs_diff == 0.0,
        },
        "ep_k6_exit_period_vs_r630_conditional": ep_exit_check,
        "all_variants_exit_period_vs_r630_conditional": exit_checks,
        "active_factor_distribution": active_distribution,
        "validation_active_distribution": validation_active_distribution,
        "factor_mean_weight_by_window": factor_mean_weight_by_window,
        "factor_active_share_by_window": factor_active_share_by_window,
        "factor_effective_share_by_window": factor_effective_share_by_window,
        "fallback_by_window": fallback_by_window,
        "fallback_equivalence": fallback_equivalence,
        "weight_score_coverage": {
            variant: coverage(field_by_variant[variant])
            for variant in c["variants"]
        },
        "injection_factor_coverage": {
            factor_key: coverage(column)
            for factor_key, column in rank_column_by_key.items()
        },
        "injection_core_correlation": injection_core_correlation,
        "residual_diagnostics": residual_diagnostics,
        "ep_dividend_rank_correlation_crosscheck": {
            "r632b_reported_mean": expected_corr,
            "r632b_reported_n_dates": c["r632b_ep_dividend_n_dates"],
            "r650_live_full_mean": observed_corr,
            "r650_live_full_n_dates": ep_div_full["n_dates"],
            "absolute_difference": (
                round(abs(float(observed_corr) - expected_corr), 10)
                if observed_corr is not None
                else None
            ),
            "tolerance": 0.001,
            "pass": bool(
                observed_corr is not None
                and abs(float(observed_corr) - expected_corr) <= 0.001
            ),
        },
        "confirmed_pairs_sha256": pair_hash,
        "r632b_work_panel_evidence": work_evidence,
        "gate_semantics": {
            "pair_table": "R577A/R578 73 confirmed pairs frozen; not retrained",
            "support": (
                "sum(binary pair votes with null macro state=0) / n_pairs_of_factor"
            ),
            "support_threshold": c["support_threshold"],
            "min_active_factors": c["min_active_factors"],
            "fallback": (
                "all 13 core factors weight 1; injected factor w_t=0 "
                "(fully exits in fallback)"
            ),
            "new_factors": (
                "EP / EP residual / dividend_yield has no pair; does not vote; "
                "w_t follows frozen K6/w1.5"
            ),
            "active_conditional": (
                "(sum of active core factor ranks + w_t * injection rank) / "
                "(n_active + w_t)"
            ),
            "weight_functions": weight_functions,
            "primary": "train-selected among 3 variants",
            "null_semantics": (
                "injection rank null skipped from both numerator and denominator"
            ),
        },
    }
    diagnostics = _round_diagnostics(diagnostics)
    return out, diagnostics


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    return _bind_r644()._prepared_preview(prepared)


def _score_binding_for_prepared(
    prepared: Any, fields: tuple[str, ...]
) -> dict[str, Any]:
    return _bind_r644()._score_binding_for_prepared(prepared, fields)


def _load_fixed_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    r644 = _bind_r644()
    base = r644._r630()._load_fixed_panel_and_prepared(Path(root))
    universe = base["universe"]
    panel, diagnostics = _conditional_panel(
        base["panel"], base["candidate_panel"], universe
    )
    p5 = base["p5"]
    c = _constants()
    extra_fields = tuple(c["score_fields"][variant] for variant in c["variants"])
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    score_binding: dict[str, Any] = {}
    for window in c["windows"]:
        base_prepared = base["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(
            base_prepared,
            panel,
            list(extra_fields),
        )
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R650A prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R650A prepared {window} dates {preview['dates']} != "
                f"{c['expected_prepared_dates'][window]}"
            )
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R650A prepared {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r644._r630().array_digest(
                base_prepared.market_data.fields["score"]
            ),
            **_score_binding_for_prepared(prepared, extra_fields),
        }
    return {
        **base,
        "panel": panel,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_diagnostics": diagnostics,
    }


def _source_binding() -> dict[str, Any]:
    p = _paths()
    items = {
        "r630": (p["r630_prereg"], p["r630_result"], p["r630_markdown"], p["r630_runner"]),
        "r632b": (p["r632b_prereg"], p["r632b_result"], p["r632b_markdown"], p["r632b_runner"]),
        "r634a": (p["r634a_prereg"], p["r634a_result"], p["r634a_markdown"], p["r634a_runner"]),
        "r636": (p["r636_prereg"], p["r636_result"], p["r636_markdown"], p["r636_runner"]),
        "r643b": (p["r643b_prereg"], p["r643b_result"], p["r643b_markdown"], p["r643b_runner"]),
        "r644": (p["r644_prereg"], p["r644_result"], p["r644_markdown"], p["r644_runner"]),
        "r645": (p["r645_prereg"], p["r645_result"], p["r645_markdown"], p["r645_runner"]),
        "r648b": (p["r648b_prereg"], p["r648b_result"], p["r648b_markdown"], p["r648b_runner"]),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in items.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    c = _constants()
    expected = {
        "r630": c["expected_r630_result_sha256"],
        "r632b": c["expected_r632b_result_sha256"],
        "r634a": c["expected_r634a_result_sha256"],
        "r636": c["expected_r636_result_sha256"],
        "r643b": c["expected_r643b_result_sha256"],
        "r644": c["expected_r644_result_sha256"],
        "r645": c["expected_r645_result_sha256"],
        "r648b": c["expected_r648b_result_sha256"],
    }
    for name, value in expected.items():
        if out[name]["result_sha256"] != value:
            raise RuntimeError(
                f"R650A source result hash changed: {name} "
                f"{out[name]['result_sha256']} != {value}"
            )
    return out


def _candidate_binding() -> dict[str, Any]:
    c = _constants()
    r644 = _bind_r644()
    r632 = r644._r632b()
    r632._ensure_runtime_registry()
    bundle, definition_hash = r632.factor_definition_bundle()
    if definition_hash != "593f26e922b93eaee7b5a22e5c7544134e23520cde3cfa2f38e6b9a01059d535":
        raise RuntimeError("R632B factor definition bundle changed")
    result = json.loads(_paths()["r632b_result"].read_text(encoding="utf-8"))
    specs = r632.candidate_specs()
    ep_spec = specs[c["ep_factor_id"]]
    ep_observed = result["metrics"]["factors"][c["ep_factor_id"]]
    if sha256(ROOT / ep_spec["custom_file"]) != ep_spec["custom_file_sha256"]:
        raise RuntimeError("EP custom definition changed")
    if ep_spec["definition_fingerprint"] != c["ep_definition_fingerprint"]:
        raise RuntimeError("EP definition fingerprint changed")
    if int(ep_observed["orientation_sign"]) != 1:
        raise RuntimeError("EP orientation_sign changed")
    if ep_observed["orientation_source"] != "declared_high":
        raise RuntimeError("EP orientation source changed")
    core_corr = ep_observed.get("core_correlation") or {}
    if core_corr.get("top_factor") != c["r632b_ep_dividend_top_factor"]:
        raise RuntimeError("R632B EP top core correlation factor changed")
    if float(core_corr.get("max_abs_mean_signed")) != c["r632b_ep_dividend_mean_corr"]:
        raise RuntimeError("R632B EP/dividend correlation magnitude changed")

    latest_payload = json.loads(_paths()["catalog_latest"].read_text(encoding="utf-8"))
    if verify_sidecar(_paths()["catalog_latest"]) != c["catalog_latest_sha256"]:
        raise RuntimeError("catalog latest sidecar changed")
    if latest_payload["snapshot_id"] != c["catalog_snapshot_id"]:
        raise RuntimeError("catalog latest snapshot id changed")
    snapshot_id = str(latest_payload["snapshot_id"]).removeprefix("sha256:")
    snapshot_path = _paths()["catalog_latest"].parent / "snapshots" / f"{snapshot_id}.json"
    if sha256(snapshot_path) != c["catalog_snapshot_sha256"]:
        raise RuntimeError("catalog snapshot bytes changed")
    if verify_sidecar(snapshot_path) != c["catalog_snapshot_sha256"]:
        raise RuntimeError("catalog snapshot sidecar changed")
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot_rows = {row["factor_id"]: row for row in snapshot["factors"]}
    dividend = snapshot_rows.get(c["dividend_factor_id"])
    if dividend is None:
        raise RuntimeError("catalog missing dividend_yield")
    if dividend["definition_fingerprint"] != c["dividend_definition_fingerprint"]:
        raise RuntimeError("dividend definition fingerprint changed")
    if dividend.get("direction") != "high":
        raise RuntimeError("dividend direction changed")
    source = dividend.get("source") or {}
    expected_source = {
        "type": "extension",
        "config_id": "alt_hs300",
        "field": "dividend_yield",
        "mode": "timeseries",
    }
    for key, value in expected_source.items():
        if source.get(key) != value:
            raise RuntimeError(f"dividend source binding changed: {key}")

    residual_parents = {
        "ep_factor_id": c["ep_factor_id"],
        "ep_definition_fingerprint": c["ep_definition_fingerprint"],
        "ep_custom_file_sha256": c["ep_custom_file_sha256"],
        "dividend_factor_id": c["dividend_factor_id"],
        "dividend_definition_fingerprint": c["dividend_definition_fingerprint"],
        "catalog_snapshot_id": c["catalog_snapshot_id"],
        "catalog_snapshot_sha256": c["catalog_snapshot_sha256"],
        "residual_algorithm_sha256": residual_algorithm_code_sha256(),
        "residual_algorithm_document": _residual_algorithm_document(),
        "residual_algorithm_source_sha256": hashlib.sha256(
            _residual_algorithm_source().encode("utf-8")
        ).hexdigest(),
    }
    return {
        "r632b_factor_definition_bundle_sha256": definition_hash,
        "catalog_snapshot_id": bundle.get("catalog_snapshot_id"),
        "factors": {
            c["ep_factor_id"]: {
                "definition_fingerprint": ep_spec["definition_fingerprint"],
                "custom_file_sha256": ep_spec["custom_file_sha256"],
            },
            c["dividend_factor_id"]: {
                "definition_fingerprint": dividend["definition_fingerprint"],
                "custom_file_sha256": None,
            },
            "r650_ep_residual": {
                "definition_fingerprint": (
                    "sha256:" + residual_algorithm_code_sha256()
                ),
                "custom_file_sha256": None,
            },
        },
        "ep_factor": {
            "factor_id": c["ep_factor_id"],
            "custom_file": ep_spec["custom_file"],
            "custom_file_sha256": ep_spec["custom_file_sha256"],
            "definition_fingerprint": ep_spec["definition_fingerprint"],
            "declared_direction": ep_observed["declared_direction"],
            "orientation_sign": ep_observed["orientation_sign"],
            "orientation_source": ep_observed["orientation_source"],
            "evaluation_direction": "high",
            "formula_text": ep_observed["formula_text"],
            "train_ic": ep_observed["train_ic"],
            "validation_ic": ep_observed["validation_ic"],
            "recent_ic": ep_observed["recent_ic"],
            "full_ic": ep_observed["full_ic"],
            "core_correlation": core_corr,
        },
        "dividend_factor": {
            "factor_id": c["dividend_factor_id"],
            "definition_fingerprint": dividend["definition_fingerprint"],
            "direction": dividend["direction"],
            "kind": dividend["kind"],
            "formula_text": dividend.get("formula_text"),
            "source": source,
            "catalog_snapshot_path": snapshot_path.relative_to(ROOT).as_posix(),
            "catalog_snapshot_sha256": c["catalog_snapshot_sha256"],
            "catalog_latest_sha256": sha256(_paths()["catalog_latest"]),
        },
        "ep_residual": {
            "factor_id": "r650_ep_residual",
            "definition": "daily OLS residual of direction-adjusted EP rank on direction-adjusted dividend rank, then daily rank percentile",
            "direction": "high",
            "train_sign_used": False,
            **residual_parents,
        },
    }


def _snapshot_binding(
    root: Path,
    universe: dict[str, Any],
    prepared_matrix: dict[str, Any],
) -> dict[str, Any]:
    return _bind_r644()._r630()._snapshot_binding(
        Path(root), universe, prepared_matrix
    )


def _runtime_binding() -> dict[str, Any]:
    return _bind_r644()._r636()._runtime_binding()


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    prepared_matrix: dict[str, Any],
    source_binding: dict[str, Any],
    universe: dict[str, Any],
    candidate_binding: dict[str, Any],
) -> dict[str, str]:
    out = _bind_r644()._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    out["ep_factor_definition_fingerprint"] = candidate_binding["ep_factor"][
        "definition_fingerprint"
    ]
    out["dividend_factor_definition_fingerprint"] = candidate_binding[
        "dividend_factor"
    ]["definition_fingerprint"]
    out["dividend_catalog_snapshot"] = candidate_binding["dividend_factor"][
        "catalog_snapshot_sha256"
    ]
    out["ep_residual_algorithm_sha256"] = candidate_binding["ep_residual"][
        "residual_algorithm_sha256"
    ]
    return out
def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R650A",
        "research_type": RESEARCH_TYPE,
        "standard_reference": c["standard_reference"],
        "question": (
            "R645 的 B_K6/K6w1.5 改善，来自 EP 相对股息率的新增信息，"
            "还是只是重复加权 ext_alt_hs300_dividend_yield 的价值暴露？"
        ),
        "hypothesis": (
            "若 EP 的增量信息成立，则先剥离股息率 rank 后的 EP_residual "
            "仍应在 validation 保持不差于 EP_control 的收益—风险画像，"
            "且其注入因子与 13 核心的最大相关显著低于 EP_control 的 0.709564；"
            "若 dividend_yield_reinforced 复制 EP_control 的收益与曲线，且 "
            "EP_residual 不改善收益或风险，则主要是股息率重复暴露；否则无法区分。"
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
        "grid_variants": list(c["grid_variants"]),
        "variant_labels": {
            variant: c["factor_labels"][c["factor_by_variant"][variant]]
            for variant in c["variants"]
        },
        "factor_by_variant": c["factor_by_variant"],
        "factor_ids": c["factor_ids"],
        "weight_params": c["weight_params"],
        "primary_variant": "train-selected variant",
        "control_variant_label": "R630 static_equal（static13_control）",
        "structural_reference_variant": c["structural_b_k6_variant"],
        "structural_reference": "R645 conditional_state_ep_b_k6_w1p5 published 9 runs",
        "supersedes": [],
        "selection_protocol": {
            "selection_policy": "train_select_validation_confirm",
            "selection_window": "train",
            "selection_cost": "2x",
            "selection_metric": "excess_sharpe_desc",
            "tie_breaker": "annual_excess_hs300_desc",
            "final_tie_breaker": "grid_order_asc",
            "grid_variants": list(c["variants"]),
            "grid_size": 3,
            "static_control_not_in_selection": True,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_filter_used_for_selection": False,
        },
        "statistics": {
            "incremental_series": "daily 2x strategy return minus HS300 return, aligned by date",
            "newey_west_lag": 20,
            "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_all_3_variants",
            "bootstrap": "moving_block_on_real_equity_curve",
            "bootstrap_block": c["bootstrap_block"],
            "bootstrap_paths": c["bootstrap_paths"],
        },
        "run_matrix": _run_matrix_document(),
        "expected_run_count": 27,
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
                    "R650A 是固定当前成分池上的纯历史 diagnostic_simulation，"
                    "用于因子正交化诊断而非新策略声明或 GBM 压力结论。"
                ),
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": 3,
                "recent_used_for_selection": False,
                "selection_metric": "train_2x_excess_sharpe_desc",
            },
        },
        "mechanism_classification_protocol": {
            "purpose": "区分增量信息 / 股息率重复暴露 / 无法区分；不替代 14 gate。",
            "thresholds": c["mechanism_thresholds"],
            "rules_in_order": [
                {
                    "label": "incremental_information",
                    "condition": (
                        "EP_residual validation 2x annual excess - EP_control "
                        "validation 2x annual excess >= +0.01 AND "
                        "EP_residual max abs mean daily corr with 13 core < 0.50 "
                        "AND EP_residual validation excess >= -0.02"
                    ),
                },
                {
                    "label": "mainly_dividend_duplicate_exposure",
                    "condition": (
                        "|dividend_reinforced validation 2x annual excess - "
                        "EP_control validation 2x annual excess| <= 0.01 AND "
                        "|dividend_reinforced full 2x annual excess - EP_control "
                        "full 2x annual excess| <= 0.01 AND "
                        "daily 2x strategy return corr(EP_control, dividend_reinforced) "
                        "in validation >= 0.80 AND incremental_information rule is false"
                    ),
                },
                {
                    "label": "indistinguishable",
                    "condition": "neither incremental_information nor mainly_dividend_duplicate_exposure",
                },
            ],
            "not_a_gate": True,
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
            ],
            "no_single_metric_veto": True,
        },
        "negative_signal_policy": {
            "standard": c["standard_reference"],
            "negative_ic_can_be_reversed_in_new_preregistration": True,
            "direction_low_represents_reverse_alpha": True,
            "weight_remains_nonnegative_exposure_budget": True,
            "no_shorting_or_leverage": True,
            "current_round_does_not_run_negative_weight_backtest": True,
            "weak_reject_redundant_disposition": "evaluate direct/add, reverse, downweight, residualize, state-gate, industry-neutral; never delete solely for weak/reject/redundant",
        },
        "variant_disposition_policy": {
            "primary_14_gate": "train-selected variant vs static13 control; fail-closed",
            "non_selected_variants": "disclose; do not call rejected",
            "ep_residual": "retain as follow-up candidate if risk improves even when return is lower; no automatic elimination",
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
        "R650A 是 diagnostic_simulation：fixed_current_constituents、historical_pit_claim=false；当前成分回溯存在幸存者/选池前视偏差，不可声称历史 PIT alpha 或升级 active。",
        "283 只固定池与 R630 完全一致；四窗口、entry70/exit40/rank20/p10/cap3/h60/stop-0.12/equal/open_t+1/无杠杆及成本梯度均冻结。",
        "机制只替换注入因子列：K=6、w_max=1.5、收缩期 w=0、fallback w=0；R645 的 K×w_max 网格和 contraction0.1 不进入 train 选择或 BH family。",
        "EP_residual 是逐日截面对 direction-adjusted rank(EP) 关于 direction-adjusted rank(dividend_yield) 的带截距 OLS 残差，再逐日 rank percentile；该顺序、方向和 MIN_CROSS_SECTION=30 固定，不允许按 train_sign 重新定向。",
        "股息率已经是 13 核心因子之一；dividend_yield_reinforced 是显式重复加权对照，不是新独立因子。",
        "EP_control 变体 9 run 必须与 R645 已发布 K6/w_max=1.5 的 stats、trade_count、metrics、relative metrics 完全一致；n_active<6 分数与 R630 conditional_equal 相同，否则 fail-closed。",
        "static13_control 直接复用 R630 static_equal 9 run，并与 R636 交叉校验；不重跑控制。",
        "27 run 全部经 R578._run_window -> StrategyBacktestService.run_with_evidence；formal evidence 只作执行证据，不把 diagnostic_simulation 升格为 project_formal。",
        "train 2x excess Sharpe 唯一主选择器；validation 只确认，recent/full 只披露。14 gate 阈值逐字沿用 R578/R630，任一失败即 rejected。",
        "月度、最差月份、bootstrap 正收益概率与 time_concentrated 仅作风险披露，不单独否决；主看长期成本后年化超额、超额 Sharpe/Sortino、Calmar、盈亏比、MDD 与跟踪误差。",
        "EP_residual 即使收益低，只要风险改善或正交性成立，即保留为后续候选，不自动淘汰；弱/reject/冗余因子应在后续预注册中评估反向、降权、残差化、状态化或行业内使用。",
        "负 IC 因子的反向使用必须在新预注册中以 direction=low（非负暴露预算）表达；不得写成杠杆、做空股票或绕过证据链。",
        "R632B/R634A 的负 IC 候选清单仅用于生成后续研究队列，不构成本轮收益或可交易性证据；高相关低波簇必须先对核心低波暴露残差化/降权。",
        "BH-FDR 跨 3 点，使用 train 日收益相对 HS300 的 NW20 单侧正超额；仅披露、不选参、不放宽门禁。",
        "数据截止 2026-11-05；不采集、不同步、不联网、不定时。行业历史为 R526 proxy，结论对行业分类修订敏感。",
        "full 3x >=6% 是压力门禁，5x 只披露。没有前向 OOS、订单、纸面目标或生产启用。",
    ]


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed_panel_and_prepared(root)
    return {
        "research_id": "R650A",
        "research_type": RESEARCH_TYPE,
        "standard_reference": _constants()["standard_reference"],
        "variants": list(_constants()["variants"]),
        "variant_labels": {
            variant: _constants()["factor_labels"][
                _constants()["factor_by_variant"][variant]
            ]
            for variant in _constants()["variants"]
        },
        "weight_params": _constants()["weight_params"],
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "score_diagnostics": loaded["score_diagnostics"],
        "residual_algorithm": {
            "document": _residual_algorithm_document(),
            "code_sha256": residual_algorithm_code_sha256(),
        },
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "candidate_factor_binding": _candidate_binding(),
        "expected_run_count": 27,
        "run_matrix": _run_matrix_document(),
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R650A preregistration already exists: {paths['prereg']}")
    loaded = _load_fixed_panel_and_prepared(root)
    universe = loaded["universe"]
    prepared_matrix = loaded["prepared_matrix"]
    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    candidate_binding = _candidate_binding()
    design = scientific_design()
    gates = _gate_definitions()
    input_hashes = _input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    c = _constants()
    residual_binding = {
        "document": _residual_algorithm_document(),
        "code_sha256": residual_algorithm_code_sha256(),
        "source_sha256": candidate_binding["ep_residual"][
            "residual_algorithm_source_sha256"
        ],
        "parent_ep_definition_fingerprint": c["ep_definition_fingerprint"],
        "parent_dividend_definition_fingerprint": c[
            "dividend_definition_fingerprint"
        ],
        "order": ["daily_rank", "daily_ols_residual", "daily_rank"],
    }
    payload = {
        "schema_version": 1,
        "research_id": "R650A",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": c["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
            "portfolio_binding_required": True,
            "universe": universe,
            "gate_definitions": gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": snapshot,
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared_matrix,
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **runtime_binding,
            },
            "source_artifact_binding": source_binding,
            "candidate_factor_binding": candidate_binding,
            "residual_algorithm_binding": residual_binding,
            "conditional_injection_semantics": loaded["score_diagnostics"][
                "gate_semantics"
            ],
            "score_semantics": {
                "core_rank_percentile": (
                    "(rank_average - 1) / max(n_non_null - 1, 1), clipped [0,1], "
                    "direction-adjusted"
                ),
                "ep_rank_percentile": (
                    "same formula and MIN_CROSS_SECTION=30 as R578 core factors; "
                    "direction high"
                ),
                "dividend_rank_percentile": (
                    "core ext_alt_hs300_dividend_yield direction-adjusted rank "
                    "percentile; direction high; used directly as C injection"
                ),
                "ep_residual": (
                    "fixed two-step: rank(EP) and rank(dividend) -> daily OLS with "
                    "intercept -> residual -> daily rank percentile; direction high"
                ),
                "null_semantics": (
                    "conditional vote null macro state = 0; rank nulls skipped in "
                    "weighted mean; all-null row stays null"
                ),
                "new_factors": (
                    "each injected factor weight w_t from frozen K6/w1.5 when rank "
                    "non-null; injected factors never participate in pair votes"
                ),
                "active_composite": (
                    "(sum(active core ranks) + w_t * injection rank) / "
                    "(n_active + w_t)"
                ),
                "fallback_composite": (
                    "w_t=0 in fallback, so (sum(13 core ranks)) / 13; every "
                    "injection factor fully exits (pure 13 core = R630 conditional_equal)"
                ),
                "weight_functions": loaded["score_diagnostics"]["gate_semantics"][
                    "weight_functions"
                ],
                "variants": list(c["variants"]),
            },
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "primary": "train-selected variant vs static13_control",
                "control": "R630 static_equal (static13_control)",
                "beats_checks": "primary minus control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "any_fail_conclusion": "rejected",
                "gate_table_row_count": 14,
                "prereg_gate_key_count": len(gates),
                "gate_table_row_count_note": (
                    "max_exposure_pct 与 no_leverage 合并为一条 "
                    "no_leverage_max_exposure 检查，因此 15 个 gate 字段由 14 条 "
                    "admission check 承载。"
                ),
            },
            "static_control_consistency_binding": {
                "r630_result_sha256": source_binding["r630"]["result_sha256"],
                "r630_preregistration_sha256": source_binding["r630"][
                    "preregistration_sha256"
                ],
                "r636_result_sha256": source_binding["r636"]["result_sha256"],
                "required_run_count": 9,
                "required_fields": [
                    "stats",
                    "trade_count",
                    "metrics",
                    "control_relative_metrics",
                ],
            },
            "structural_consistency_binding": {
                "ep_control_k6_w1p5_vs_r645_published": {
                    "r645_result_sha256": source_binding["r645"]["result_sha256"],
                    "r645_variant": "conditional_state_ep_b_k6_w1p5",
                    "variant": c["structural_b_k6_variant"],
                    "required_run_count": 9,
                    "required_fields": [
                        "stats",
                        "trade_count",
                        "metrics",
                        "relative_metrics",
                    ],
                    "required_numbers": {
                        "full_2x_excess_hs300_annual": 0.18912153,
                        "validation_2x_excess_hs300_annual": 0.00273556,
                        "recent_2x_excess_hs300": 0.07493326,
                    },
                },
                "all_variants_n_active_lt6_vs_r630_conditional": {
                    "r630_result_sha256": source_binding["r630"]["result_sha256"],
                    "note": (
                        "分数级核对：n_active<6 时 w_t=0，三个变体 score "
                        "必须等于 R630 conditional_equal score"
                    ),
                },
            },
            "performance_priority": design["performance_priority"],
            "mechanism_classification_protocol": design[
                "mechanism_classification_protocol"
            ],
            "negative_signal_policy": design["negative_signal_policy"],
            "variant_disposition_policy": design["variant_disposition_policy"],
            "score_diagnostics": loaded["score_diagnostics"],
        },
        "sample": {
            "coverage": {
                "start": str(c["coverage_start"]),
                "end": str(c["coverage_end"]),
                "sessions": 725,
            },
            **{
                window: {
                    "start": str(c["windows"][window][0]),
                    "end": str(c["windows"][window][1]),
                    "load_start": prepared_matrix[window]["start"],
                    "load_end": prepared_matrix[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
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
            "R630 kline full + four window trees, v3 tree, industry hash, membership hash and 73-pair hash are bound",
            "prepared matrix symbols/dates/rows/close_sha256 and all three variant score arrays are measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "EP and dividend definition fingerprints, catalog snapshot and custom EP file hash are bound",
            "EP_residual two-step algorithm document, source and code hash are bound before any return run",
            "R630/R632B/R634A/R643B/R644/R645/R648B runner, preregistration, result and markdown hashes are bound",
            "EP_control K6/w_max=1.5 nine runs must reproduce R645 published stats/trades/metrics/relative metrics exactly",
            "All three variants n_active<6 scores equal R630 conditional_equal exactly; all fallback scores equal pure 13-core composite",
            "3 variants × four windows × 2x/3x plus full 5x = 27 runs",
            "train-only selector uses 2x excess Sharpe desc, annual excess desc, then frozen grid order; validation/recent/full/control never select",
            "R578/R630 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
            "BH-FDR is a 3-point disclosure family against positive HS300 excess; it never selects or gates a variant",
            "monthly, worst-month, bootstrap positive probability and time concentration are diagnostic-only and never veto",
            "EP_residual is retained as a follow-up candidate when risk improves even if return is lower",
            "negative-IC factor reuse is listed as future research only; no negative-weight backtest is run here",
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
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _assert_diagnostics_equal(
    actual: Any,
    expected: Any,
    *,
    path: str = "",
    tolerance: float = 1e-9,
) -> None:
    if type(actual) is not type(expected):
        raise RuntimeError(f"{path}: type {type(actual).__name__} != {type(expected).__name__}")
    if isinstance(actual, dict):
        if set(actual) != set(expected):
            raise RuntimeError(
                f"{path}: keys only_actual={sorted(set(actual) - set(expected))} "
                f"only_expected={sorted(set(expected) - set(actual))}"
            )
        for key in sorted(actual):
            _assert_diagnostics_equal(
                actual[key], expected[key], path=f"{path}/{key}", tolerance=tolerance
            )
        return
    if isinstance(actual, list):
        if len(actual) != len(expected):
            raise RuntimeError(f"{path}: length {len(actual)} != {len(expected)}")
        for index, (left, right) in enumerate(zip(actual, expected, strict=True)):
            _assert_diagnostics_equal(
                left, right, path=f"{path}/{index}", tolerance=tolerance
            )
        return
    if isinstance(actual, float) and isinstance(expected, float):
        if abs(actual - expected) > tolerance:
            raise RuntimeError(
                f"{path}: {actual!r} != {expected!r} (abs={abs(actual - expected)!r})"
            )
        return
    if actual != expected:
        raise RuntimeError(f"{path}: {actual!r} != {expected!r}")


def _verify_binding(
    root: Path = ROOT, *, with_prepared: bool = False
) -> dict[str, Any]:
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(
        paths["prereg"].read_bytes()
    )
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != "R650A" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R650A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R650A runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R650A prereg gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R650A universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R650A historical PIT claim must be false")
    c = _constants()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R650A variants changed")
    if prereg.parameters.get("weight_params") != c["weight_params"]:
        raise RuntimeError("R650A weight grid changed")
    if (
        prereg.parameters.get("mechanism_classification_protocol", {})
        .get("thresholds")
        != c["mechanism_thresholds"]
    ):
        raise RuntimeError("R650A mechanism classification thresholds changed")
    universe = _bind_r644()._r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R650A fixed universe changed: {key}")
    if (
        universe["current_members"]["sha256"]
        != frozen_universe["current_members"]["sha256"]
    ):
        raise RuntimeError("R650A current_members.json changed")

    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": _bind_r644()._r630().tree_hash(paths["kline"]),
        "kline_daily_enriched_through_2026_11_05": _bind_r644()._r630().tree_hash(
            paths["kline"], None, c["end"]
        ),
        "v3_timeseries": _bind_r644()._r630().tree_hash(paths["v3"]),
        "membership_sha256": sha256(paths["membership"]),
        "industry_sha256": sha256(paths["industry"]),
        "confirmed_pairs_sha256": _bind_r644()._r578().confirmed_pair_hash(
            _bind_r644()._r578().load_confirmed_pairs(root)
        ),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R650A input changed: {key}")
    if (
        actual_snapshot["confirmed_pairs_sha256"]
        != c["expected_confirmed_pairs_sha256"]
    ):
        raise RuntimeError("R650A confirmed pair hash differs from requested freeze")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _bind_r644()._r630().tree_hash(
            paths["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R650A window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R650A runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R650A runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R650A published source artifact bytes changed")
    candidate_binding = _candidate_binding()
    if candidate_binding != prereg.parameters["candidate_factor_binding"]:
        raise RuntimeError("R650A candidate factor definition binding changed")
    residual_binding = prereg.parameters.get("residual_algorithm_binding") or {}
    if residual_binding.get("code_sha256") != residual_algorithm_code_sha256():
        raise RuntimeError("R650A residual algorithm code hash changed")
    if residual_binding.get("document") != _residual_algorithm_document():
        raise RuntimeError("R650A residual algorithm document changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "universe": universe,
        "snapshot_binding": snapshot,
        "runtime_code_binding": frozen_runtime,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
    }
    if with_prepared:
        loaded = _load_fixed_panel_and_prepared(root)
        if (
            loaded["prepared_matrix"]
            != prereg.parameters["prepared_matrix_binding"]["windows"]
        ):
            raise RuntimeError("R650A prepared matrix binding mismatch")
        if (
            loaded["score_binding"]
            != prereg.parameters["prepared_matrix_binding"]["score_binding"]
        ):
            raise RuntimeError("R650A variant score binding mismatch")
        try:
            _assert_diagnostics_equal(
                loaded["score_diagnostics"],
                prereg.parameters["score_diagnostics"],
            )
        except RuntimeError as exc:
            raise RuntimeError(f"R650A score diagnostics changed: {exc}") from exc
        if (
            loaded["universe"]["selected_symbols_sha256"]
            != universe["selected_symbols_sha256"]
        ):
            raise RuntimeError("R650A fixed universe mismatch between builds")
        computed_inputs = _input_hashes(
            snapshot,
            runtime_binding,
            loaded["prepared_matrix"],
            source_binding,
            universe,
            candidate_binding,
        )
        if computed_inputs != prereg.input_hashes:
            raise RuntimeError("R650A input_hashes no longer match frozen measurement")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R650A",
        "research_type": RESEARCH_TYPE,
        "standard_reference": _constants()["standard_reference"],
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": _gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "score_diagnostics": binding["score_diagnostics"],
        "residual_algorithm": {
            "document": _residual_algorithm_document(),
            "code_sha256": residual_algorithm_code_sha256(),
        },
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "expected_run_count": 27,
        "run_matrix": _run_matrix_document(),
    }
def _gate_definitions() -> dict[str, Any]:
    return dict(_bind_r644()._gate_definitions())


def _metric_row(run: dict[str, Any], window: str, cost: str) -> dict[str, Any]:
    return _bind_r644()._metric_row(run, window, cost)


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return _bind_r644()._public_run(run)


def _variant_public(
    variant: str, runs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    return _bind_r644()._variant_public(variant, runs)


def _relative_metrics_for_variant(
    variant: str,
    runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    return _bind_r644()._relative_metrics_for_variant(
        variant, runs, hs300, equal_weight
    )


def _compare_run_variant(
    *,
    label: str,
    variant: str,
    actual_runs: dict[str, dict[str, Any]],
    expected_variant: dict[str, Any],
    actual_relative: dict[str, Any],
    expected_relative: dict[str, Any],
) -> dict[str, Any]:
    return _bind_r644()._compare_run_variant(
        label=label,
        variant=variant,
        actual_runs=actual_runs,
        expected_variant=expected_variant,
        actual_relative=actual_relative,
        expected_relative=expected_relative,
    )


def _static_control_crosscheck() -> dict[str, Any]:
    return _bind_r644()._static_control_crosscheck()


def _select_primary_variant(
    points: list[dict[str, Any]],
) -> dict[str, Any] | None:
    return _r643b()._select_primary_variant(points)


def _attach_bh_fdr(
    points: list[dict[str, Any]],
    raw_train_2x: dict[str, dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    c = _constants()
    r644 = _bind_r644()
    p_values: list[float] = []
    for point in points:
        variant = str(point["params"]["variant"])
        strategy_returns = r644._r554()._curve_returns(
            raw_train_2x[variant]["curve"]
        )
        dates = sorted(set(strategy_returns).intersection(hs300))
        values = [
            float(strategy_returns[day]) - float(hs300[day]) for day in dates
        ]
        stats = r644._r601()._nw_one_sided(values)
        point["p_value"] = stats["p_value"]
        point["nw_t"] = stats["nw_t"]
        point["mean_daily_delta"] = stats["mean_daily_delta"]
        point["n_dates"] = stats["n_dates"]
        point["bh_p_role"] = "positive_excess_vs_hs300"
        if point["p_value"] is None:
            raise RuntimeError(f"R650A missing NW p-value for {variant}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = (
            round(float(q_value), 10) if q_value is not None else None
        )
        if point["q_value"] is None:
            raise RuntimeError(
                f"R650A missing BH q-value for {point['parameter']}"
            )
        point["bh_significant_q_le_0_20"] = (
            float(point["q_value"]) <= c["bh_q_max"]
        )
        point["bh_significant_p_le_0_05"] = (
            float(point["p_value"]) <= 0.05
        )
    return {
        "method": (
            "newey_west_lag20_one_sided_positive_excess_vs_hs300_"
            "then_benjamini_hochberg"
        ),
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "baseline": "HS300 daily return",
        "newey_west_lag": c["nw_lag"],
        "bh_q_max_reported": c["bh_q_max"],
        "p_values": {
            point["parameter"]: point["p_value"] for point in points
        },
        "q_values": {
            point["parameter"]: point["q_value"] for point in points
        },
        "q_le_0_20": [
            point["parameter"]
            for point in points
            if point["bh_significant_q_le_0_20"]
        ],
    }


def _standard_parameter_mc_diagnostic(
    points: list[dict[str, Any]],
) -> dict[str, Any]:
    constraints = {
        "min_train_annual": 0.0,
        "max_mdd": -0.20,
        "min_trades": 20,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {},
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


def _evaluate_gate(
    runs: dict[str, dict[str, Any]],
    primary_variant: str,
    control_variant: str,
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    gates: dict[str, Any],
) -> dict[str, Any]:
    return _bind_r644()._evaluate_gate(
        runs,
        primary_variant,
        control_variant,
        primary_relative,
        control_relative,
        hs300,
        equal_weight,
        gates,
        "static",
    )


def _mirror_gate_disclosure(
    static_relative: dict[str, Any],
    selected_relative: dict[str, Any],
    selected_variant: str,
    r630_static_published: dict[str, Any],
    c: dict[str, Any],
) -> dict[str, Any]:
    return _bind_r644()._mirror_gate_disclosure(
        static_relative,
        selected_relative,
        selected_variant,
        r630_static_published,
        c,
    )


def _beta_alpha_validation(
    run: dict[str, Any], hs300: dict[str, float]
) -> dict[str, Any]:
    return _bind_r644()._beta_alpha_validation(run, hs300)


def _publish_with_retry(
    *, result: ResearchResultEnvelope, markdown: str, attachments: list[tuple[str, bytes]]
) -> Any:
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r650a_ep_dividend_orthogonalization_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R650A: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _bind_r644()._r554()._curve_returns(run["curve"])


def _aligned_daily_excess(
    run: dict[str, Any], hs300: dict[str, float]
) -> tuple[list[str], np.ndarray]:
    strategy = _curve_returns(run)
    days = sorted(set(strategy).intersection(hs300))
    values = np.asarray(
        [float(strategy[day]) - float(hs300[day]) for day in days],
        dtype=np.float64,
    )
    return days, values


def _avg_win_loss_ratio(trades: list[dict[str, Any]]) -> float | None:
    wins = [
        float(trade["pnl_pct"])
        for trade in trades
        if isinstance(trade.get("pnl_pct"), (int, float))
        and float(trade["pnl_pct"]) > 0.0
    ]
    losses = [
        abs(float(trade["pnl_pct"]))
        for trade in trades
        if isinstance(trade.get("pnl_pct"), (int, float))
        and float(trade["pnl_pct"]) < 0.0
    ]
    if not wins or not losses:
        return None
    return float(statistics.mean(wins) / statistics.mean(losses))


def _monthly_diagnostics(
    run: dict[str, Any], hs300: dict[str, float]
) -> dict[str, Any]:
    strategy = _curve_returns(run)
    days = sorted(set(strategy).intersection(hs300))
    grouped: dict[str, list[str]] = {}
    for day in days:
        grouped.setdefault(day[:7], []).append(day)
    monthly_excess: list[float] = []
    for month in sorted(grouped):
        month_days = grouped[month]
        strategy_total = float(
            np.prod([1.0 + float(strategy[day]) for day in month_days]) - 1.0
        )
        hs300_total = float(
            np.prod([1.0 + float(hs300[day]) for day in month_days]) - 1.0
        )
        if 1.0 + hs300_total > 0.0:
            monthly_excess.append(
                (1.0 + strategy_total) / (1.0 + hs300_total) - 1.0
            )
    if not monthly_excess:
        return {"n_months": 0}
    positive = [value for value in monthly_excess if value > 0.0]
    total_positive = sum(positive)
    return {
        "n_months": len(monthly_excess),
        "positive_months": len(positive),
        "positive_month_share": round(len(positive) / len(monthly_excess), 8),
        "mean_monthly_excess": round(float(np.mean(monthly_excess)), 8),
        "worst_month_excess": round(float(np.min(monthly_excess)), 8),
        "best_month_excess": round(float(np.max(monthly_excess)), 8),
        "top_1_month_share_of_positive_excess": (
            round(max(positive) / total_positive, 8)
            if total_positive > 0.0
            else None
        ),
        "monthly_excess": [round(value, 8) for value in monthly_excess],
    }


def _time_concentration(daily_excess: np.ndarray) -> dict[str, Any]:
    if daily_excess.size == 0:
        return {"n_days": 0}
    positive = daily_excess[daily_excess > 0.0]
    total_positive = float(positive.sum())
    ordered = np.sort(daily_excess)[::-1]
    def top_share(fraction: float) -> float | None:
        if total_positive <= 0.0:
            return None
        count = max(1, int(np.ceil(fraction * daily_excess.size)))
        return round(float(ordered[:count].sum()) / total_positive, 8)
    return {
        "n_days": int(daily_excess.size),
        "positive_day_share": round(float(np.mean(daily_excess > 0.0)), 8),
        "top_5pct_days_share_of_positive_excess": top_share(0.05),
        "top_10pct_days_share_of_positive_excess": top_share(0.10),
        "total_positive_excess": round(total_positive, 8),
        "total_excess": round(float(daily_excess.sum()), 8),
    }


def _performance_row(
    run: dict[str, Any], hs300: dict[str, float], window: str, cost: str
) -> dict[str, Any]:
    days, excess = _aligned_daily_excess(run, hs300)
    if excess.size == 0:
        return {"window": window, "cost": cost, "status": "no_observations"}
    mean_daily = float(excess.mean())
    annualized_mean = mean_daily * 252.0
    tracking_error = float(excess.std(ddof=0) * np.sqrt(252.0))
    downside_dev = float(
        np.sqrt(np.mean(np.minimum(excess, 0.0) ** 2)) * np.sqrt(252.0)
    )
    stats = run["stats"]
    metrics = run["metrics"]
    annual_return = float(stats.get("annual_return") or 0.0)
    max_drawdown = float(stats.get("max_drawdown") or 0.0)
    mdd_abs = abs(max_drawdown)
    calmar = annual_return / mdd_abs if mdd_abs > 1e-12 else None
    excess_annual = float(metrics["excess_hs300_annual"])
    excess_calmar = excess_annual / mdd_abs if mdd_abs > 1e-12 else None
    excess_sharpe_te = (
        annualized_mean / tracking_error if tracking_error > 1e-12 else None
    )
    excess_sortino = (
        annualized_mean / downside_dev if downside_dev > 1e-12 else None
    )
    monthly = _monthly_diagnostics(run, hs300)
    concentration = _time_concentration(excess)
    return {
        "status": "ok",
        "window": window,
        "cost": cost,
        "observations": int(excess.size),
        "start": run["start"],
        "end": run["end"],
        "annual_return": annual_return,
        "total_return": float(stats.get("total_return") or 0.0),
        "max_drawdown": max_drawdown,
        "sharpe": stats.get("sharpe"),
        "sortino": stats.get("sortino"),
        "calmar": calmar,
        "profit_factor": stats.get("profit_factor"),
        "win_rate": stats.get("win_rate"),
        "avg_win_loss_ratio": _avg_win_loss_ratio(run.get("trades") or []),
        "trade_count": int(run["trade_count"]),
        "avg_exposure": stats.get("avg_exposure"),
        "excess_hs300_annual": excess_annual,
        "cumulative_excess_hs300": metrics.get("comparison", {}).get(
            "excess_hs300"
        ),
        "excess_sharpe": metrics.get("excess_sharpe"),
        "excess_sharpe_tracking_error": excess_sharpe_te,
        "excess_sortino": excess_sortino,
        "excess_calmar": excess_calmar,
        "annualized_mean_daily_excess": annualized_mean,
        "tracking_error_annual": tracking_error,
        "downside_capture": metrics.get("downside_capture"),
        "upside_capture": metrics.get("upside_capture"),
        "monthly_diagnostic": monthly,
        "time_concentration_diagnostic": concentration,
        "metric_definitions": {
            "calmar": "stats.annual_return / abs(stats.max_drawdown)",
            "excess_calmar": "metrics.excess_hs300_annual / abs(stats.max_drawdown)",
            "excess_sortino": (
                "annualized mean daily excess / annualized downside deviation of "
                "negative daily excess (diagnostic, not gate)"
            ),
            "tracking_error_annual": "std(daily excess, ddof=0) * sqrt(252)",
            "excess_sharpe_tracking_error": (
                "annualized mean daily excess / tracking_error_annual"
            ),
            "avg_win_loss_ratio": (
                "mean winning trade pnl_pct / mean absolute losing trade pnl_pct"
            ),
        },
    }


def _strategy_return_corr(
    run_a: dict[str, Any], run_b: dict[str, Any]
) -> dict[str, Any]:
    a = _curve_returns(run_a)
    b = _curve_returns(run_b)
    days = sorted(set(a).intersection(b))
    if len(days) < 30:
        return {"n_dates": len(days), "correlation": None}
    left = np.asarray([float(a[day]) for day in days], dtype=np.float64)
    right = np.asarray([float(b[day]) for day in days], dtype=np.float64)
    diff = left - right
    return {
        "n_dates": len(days),
        "correlation": float(np.corrcoef(left, right)[0, 1]),
        "mean_abs_daily_return_diff": float(np.mean(np.abs(diff))),
        "annualized_tracking_error_return_diff": float(
            np.std(diff, ddof=0) * np.sqrt(252.0)
        ),
        "cumulative_return_a": float(np.prod(1.0 + left) - 1.0),
        "cumulative_return_b": float(np.prod(1.0 + right) - 1.0),
    }


def _variant_comparison_rows(
    relative: dict[str, dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    performance: dict[str, dict[str, dict[str, Any]]],
    c: dict[str, Any],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        factor_key = c["factor_by_variant"][variant]
        rel = relative[variant]
        perf_val = performance[variant]["validation"]["2x"]
        perf_full = performance[variant]["full"]["2x"]
        row = {
            "variant": variant,
            "label": c["factor_labels"][factor_key],
            "factor_key": factor_key,
            "factor_id": c["factor_ids"][factor_key],
            "K": int(c["weight_params"][variant]["K"]),
            "w_max": float(c["weight_params"][variant]["w_max"]),
            "contraction_w": float(
                c["weight_params"][variant]["contraction_w"]
            ),
            "train_2x_excess": float(
                runs[f"{variant}|train|2x"]["metrics"]["excess_hs300_annual"]
            ),
            "validation_2x_excess": float(
                rel["validation_excess_hs300_annual"]
            ),
            "recent_2x_excess": float(rel["excess_hs300_recent"]),
            "full_2x_excess": float(rel["excess_hs300_annual"]),
            "full_3x_excess": float(
                runs[f"{variant}|full|3x"]["metrics"]["excess_hs300_annual"]
            ),
            "full_5x_excess": float(
                runs[f"{variant}|full|5x"]["metrics"]["excess_hs300_annual"]
            ),
            "excess_sharpe": rel.get("excess_sharpe"),
            "downside_capture": rel.get("downside_capture"),
            "upside_capture": rel.get("upside_capture"),
            "validation_mdd": perf_val["max_drawdown"],
            "validation_tracking_error": perf_val["tracking_error_annual"],
            "validation_excess_sortino": perf_val["excess_sortino"],
            "validation_calmar": perf_val["calmar"],
            "full_mdd": perf_full["max_drawdown"],
            "full_calmar": perf_full["calmar"],
            "full_profit_factor": perf_full["profit_factor"],
            "full_win_rate": perf_full["win_rate"],
            "full_avg_win_loss_ratio": perf_full["avg_win_loss_ratio"],
            "validation_meets_minus_2pct": float(
                rel["validation_excess_hs300_annual"]
            )
            >= -0.02,
            "validation_gap_to_noise_floor": round(
                float(rel["validation_excess_hs300_annual"]) + 0.02, 10
            ),
        }
        rows.append(row)
    by_label = {row["label"]: row for row in rows}
    ep = by_label["EP_control"]
    residual = by_label["EP_residual"]
    dividend = by_label["dividend_yield_reinforced"]
    compared_keys = (
        "train_2x_excess",
        "validation_2x_excess",
        "recent_2x_excess",
        "full_2x_excess",
        "full_3x_excess",
        "full_5x_excess",
        "excess_sharpe",
        "validation_mdd",
        "validation_tracking_error",
        "validation_excess_sortino",
        "validation_calmar",
        "full_mdd",
        "full_calmar",
        "full_profit_factor",
        "full_win_rate",
        "full_avg_win_loss_ratio",
    )
    def delta(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for key in compared_keys:
            lv = left.get(key)
            rv = right.get(key)
            out[key] = (
                round(float(lv) - float(rv), 10)
                if isinstance(lv, (int, float))
                and not isinstance(lv, bool)
                and isinstance(rv, (int, float))
                and not isinstance(rv, bool)
                else None
            )
        return out
    replication = {
        window: _strategy_return_corr(
            runs[f"{c['variants'][0]}|{window}|2x"],
            runs[f"{c['variants'][2]}|{window}|2x"],
        )
        for window in ("train", "validation", "recent", "full")
    }
    return {
        "rows": rows,
        "delta_ep_residual_minus_ep": delta(residual, ep),
        "delta_dividend_reinforced_minus_ep": delta(dividend, ep),
        "dividend_replication_of_ep": {
            "method": "daily 2x strategy return Pearson correlation and metric deltas",
            "windows": replication,
            "interpretation": (
                "corr 越高、validation/full 超额差越小，越像单纯的股息率重复加权；"
                "相关不等于收益归因，需与 14 gate 和残差正交性一起解读。"
            ),
        },
    }


def _mechanism_classification(
    relative: dict[str, dict[str, Any]],
    performance: dict[str, dict[str, dict[str, Any]]],
    comparison: dict[str, Any],
    score_diagnostics: dict[str, Any],
    c: dict[str, Any],
) -> dict[str, Any]:
    ep_variant = c["variants"][0]
    residual_variant = c["variants"][1]
    dividend_variant = c["variants"][2]
    ep = relative[ep_variant]
    residual = relative[residual_variant]
    dividend = relative[dividend_variant]
    ep_val = float(ep["validation_excess_hs300_annual"])
    residual_val = float(residual["validation_excess_hs300_annual"])
    dividend_val = float(dividend["validation_excess_hs300_annual"])
    ep_full = float(ep["excess_hs300_annual"])
    residual_full = float(residual["excess_hs300_annual"])
    dividend_full = float(dividend["excess_hs300_annual"])
    b_delta = residual_val - ep_val
    c_val_abs_delta = abs(dividend_val - ep_val)
    c_full_abs_delta = abs(dividend_full - ep_full)
    b_corr = score_diagnostics["injection_core_correlation"]["ep_residual"][
        "max_abs_mean_signed"
    ]
    a_corr = score_diagnostics["injection_core_correlation"]["ep"][
        "max_abs_mean_signed"
    ]
    c_corr = comparison["dividend_replication_of_ep"]["windows"][
        "validation"
    ]["correlation"]
    thresholds = c["mechanism_thresholds"]
    rule_incremental = bool(
        b_delta >= float(thresholds["incremental_validation_delta_min"])
        and b_corr is not None
        and float(b_corr) < float(thresholds["incremental_max_core_corr_max"])
        and residual_val >= float(thresholds["incremental_validation_noise_floor"])
    )
    rule_duplicate = bool(
        c_val_abs_delta <= float(thresholds["duplicate_abs_validation_delta_max"])
        and c_full_abs_delta <= float(thresholds["duplicate_abs_full_delta_max"])
        and c_corr is not None
        and float(c_corr) >= float(thresholds["duplicate_strategy_corr_min"])
        and not rule_incremental
    )
    if rule_incremental:
        category = "incremental_information_established"
    elif rule_duplicate:
        category = "mainly_dividend_duplicate_exposure"
    else:
        category = "indistinguishable"
    ep_val_perf = performance[ep_variant]["validation"]["2x"]
    residual_val_perf = performance[residual_variant]["validation"]["2x"]
    ep_full_perf = performance[ep_variant]["full"]["2x"]
    residual_full_perf = performance[residual_variant]["full"]["2x"]
    mdd_delta = float(residual_full_perf["max_drawdown"]) - float(
        ep_full_perf["max_drawdown"]
    )
    te_delta_rel = (
        (
            float(residual_val_perf["tracking_error_annual"])
            - float(ep_val_perf["tracking_error_annual"])
        )
        / abs(float(ep_val_perf["tracking_error_annual"]))
        if abs(float(ep_val_perf["tracking_error_annual"])) > 1e-12
        else None
    )
    downside_delta = (
        float(residual_val_perf["downside_capture"])
        - float(ep_val_perf["downside_capture"])
        if isinstance(residual_val_perf.get("downside_capture"), (int, float))
        and isinstance(ep_val_perf.get("downside_capture"), (int, float))
        else None
    )
    sortino_delta = (
        float(residual_val_perf["excess_sortino"])
        - float(ep_val_perf["excess_sortino"])
        if isinstance(residual_val_perf.get("excess_sortino"), (int, float))
        and isinstance(ep_val_perf.get("excess_sortino"), (int, float))
        else None
    )
    calmar_delta = (
        float(residual_full_perf["calmar"]) - float(ep_full_perf["calmar"])
        if isinstance(residual_full_perf.get("calmar"), (int, float))
        and isinstance(ep_full_perf.get("calmar"), (int, float))
        else None
    )
    risk_improvement = bool(
        (mdd_delta is not None and mdd_delta >= 0.005)
        or (te_delta_rel is not None and te_delta_rel <= -0.05)
        or (downside_delta is not None and downside_delta <= -0.05)
        or (sortino_delta is not None and sortino_delta >= 0.05)
        or (calmar_delta is not None and calmar_delta >= 0.05)
    )
    orthogonality_improvement = bool(
        a_corr is not None
        and b_corr is not None
        and float(b_corr) <= float(a_corr) - 0.05
    )
    retain = bool(orthogonality_improvement or risk_improvement or b_delta > 0.0)
    if retain and (orthogonality_improvement or risk_improvement):
        disposition = "retain_for_followup_candidate"
    elif orthogonality_improvement:
        disposition = "retain_as_orthogonal_control_candidate"
    else:
        disposition = "retain_as_diagnostic_reference_no_auto_elimination"
    return {
        "category": category,
        "rule_trace": {
            "incremental_information": rule_incremental,
            "mainly_dividend_duplicate_exposure": rule_duplicate,
            "thresholds": thresholds,
            "ep_residual_validation_delta_vs_ep": round(b_delta, 10),
            "ep_residual_max_core_corr": b_corr,
            "ep_control_max_core_corr": a_corr,
            "dividend_validation_abs_delta_vs_ep": round(c_val_abs_delta, 10),
            "dividend_full_abs_delta_vs_ep": round(c_full_abs_delta, 10),
            "dividend_ep_validation_return_corr": c_corr,
            "discordant_reasons": [
                reason
                for reason, condition in (
                    ("incremental_rule_false", not rule_incremental),
                    ("duplicate_rule_false", not rule_duplicate),
                )
                if condition
            ],
        },
        "ep_residual_vs_ep": {
            "validation_excess_delta": round(b_delta, 10),
            "full_excess_delta": round(residual_full - ep_full, 10),
            "max_core_corr_delta": (
                round(float(b_corr) - float(a_corr), 10)
                if b_corr is not None and a_corr is not None
                else None
            ),
            "mdd_delta_full_2x": round(mdd_delta, 10),
            "tracking_error_relative_delta_validation": (
                round(te_delta_rel, 10) if te_delta_rel is not None else None
            ),
            "downside_capture_delta_validation": (
                round(downside_delta, 10) if downside_delta is not None else None
            ),
            "excess_sortino_delta_validation": (
                round(sortino_delta, 10) if sortino_delta is not None else None
            ),
            "calmar_delta_full_2x": (
                round(calmar_delta, 10) if calmar_delta is not None else None
            ),
            "risk_improvement": risk_improvement,
            "orthogonality_improvement": orthogonality_improvement,
        },
        "ep_residual_disposition": {
            "status": disposition,
            "retained": retain,
            "reason": (
                "即使收益较低，只要正交性或风险指标改善即保留为后续候选；"
                "不因单一收益/月度/bootstrap 诊断自动淘汰。"
            ),
        },
    }


def _variant_dispositions(
    selected_variant: str,
    gate_pass: bool,
    mechanism: dict[str, Any],
    c: dict[str, Any],
) -> list[dict[str, Any]]:
    ep_variant, residual_variant, dividend_variant = c["variants"]
    dispositions = [
        {
            "variant": ep_variant,
            "label": "EP_control",
            "status": "reference_control",
            "reason": "必须逐位复现 R645 K6/w1.5；作为 EP 基线，不是本轮新候选。",
        },
        {
            "variant": residual_variant,
            "label": "EP_residual",
            "status": mechanism["ep_residual_disposition"]["status"],
            "reason": mechanism["ep_residual_disposition"]["reason"],
        },
        {
            "variant": dividend_variant,
            "label": "dividend_yield_reinforced",
            "status": (
                "duplicate_control_retain_as_negative_knowledge"
                if mechanism["category"] == "mainly_dividend_duplicate_exposure"
                else (
                    "selected_diagnostic_candidate"
                    if selected_variant == dividend_variant and gate_pass
                    else "disclosure_only_reverse_or_downweight_candidate"
                )
            ),
            "reason": (
                "股息率已是核心因子；本变体是显式重复加权对照，"
                "不自动视为新独立 alpha。若 14 gate 通过，仅作诊断候选，"
                "后续应评估降权/残差化而非重复叠加。"
            ),
        },
    ]
    return dispositions


def _negative_weight_candidates() -> dict[str, Any]:
    c = _constants()
    payload = json.loads(_paths()["r632b_result"].read_text(encoding="utf-8"))
    factors = payload["metrics"]["factors"]
    def row(factor_id: str, category: str, reason: str) -> dict[str, Any]:
        value = factors[factor_id]
        core = value.get("core_correlation") or {}
        return {
            "factor_id": factor_id,
            "label": value.get("label"),
            "category": category,
            "orientation_sign": value.get("orientation_sign"),
            "declared_direction": value.get("declared_direction"),
            "tier": value.get("tier"),
            "train_ic": value.get("train_ic"),
            "validation_ic": value.get("validation_ic"),
            "recent_ic": value.get("recent_ic"),
            "full_ic": value.get("full_ic"),
            "max_core_corr": core.get("max_abs_mean_signed"),
            "top_core_factor": core.get("top_factor"),
            "reason": reason,
            "suggested_action": (
                "residualize_against_top_core_then_reverse_or_downweight"
                if float(core.get("max_abs_mean_signed") or 0.0) >= 0.50
                else "reverse_direction_low_or_state_gate"
            ),
            "research_only": True,
        }
    def reason_for(factor_id: str) -> tuple[str, str]:
        value = factors[factor_id]
        train = float(value.get("train_ic") or 0.0)
        validation = float(value.get("validation_ic") or 0.0)
        core = value.get("core_correlation") or {}
        max_corr = float(core.get("max_abs_mean_signed") or 0.0)
        orientation = int(value.get("orientation_sign") or 1)
        if orientation == -1:
            return (
                "raw_negative_orientation",
                "R632B 已按 train 方向翻转；原始 IC 为负，后续可用 direction=low 显式表达反向 alpha。",
            )
        if train > 0.0 and validation < 0.0:
            if max_corr >= 0.50:
                return (
                    "train_positive_validation_negative_high_corr",
                    "train 为正但 validation 翻转，且与核心高相关；先残差化/降权，再测试反向或状态门控。",
                )
            return (
                "train_positive_validation_negative_low_corr",
                "train 为正但 validation 翻转、核心相关低；适合后续预注册反向（direction=low）或状态门控检验。",
            )
        if max_corr >= 0.80:
            return (
                "high_core_redundancy",
                "与核心低波/流动性暴露高度重复；不能当独立 alpha，应先残差化/降权。",
            )
        return (
            "reject_or_weak_reuse_candidate",
            "弱/reject 不删除；按新规范评估直接加入、反向、降权、残差、状态化或行业内使用。",
        )
    priority_rows = []
    for factor_id in c["negative_weight_priority_ids"]:
        if factor_id not in factors:
            raise RuntimeError(f"R632B missing negative-weight priority factor: {factor_id}")
        category, reason = reason_for(factor_id)
        priority_rows.append(row(factor_id, category, reason))
    negative_rows = []
    for factor_id, value in factors.items():
        train = float(value.get("train_ic") or 0.0)
        validation = float(value.get("validation_ic") or 0.0)
        if train > 0.0 and validation < 0.0:
            category, reason = reason_for(factor_id)
            negative_rows.append(row(factor_id, category, reason))
    raw_negative_rows = []
    for factor_id, value in factors.items():
        if int(value.get("orientation_sign") or 1) == -1:
            category, reason = reason_for(factor_id)
            raw_negative_rows.append(row(factor_id, category, reason))
    return {
        "source": "R632B frozen factor screen result (research-only)",
        "source_result_sha256": sha256(_paths()["r632b_result"]),
        "policy_reference": c["standard_reference"],
        "method": (
            "从 R632B 冻结结果提取 train 正/validation 负、orientation_sign=-1、"
            "以及与核心高相关的因子；仅生成后续研究队列，不运行负权重回测。"
        ),
        "negative_weight_semantics": (
            "后续必须以 direction=low 表达反向 alpha；权重仍为非负暴露预算，"
            "不得写成杠杆或做空股票。"
        ),
        "priority_candidates": priority_rows,
        "all_train_positive_validation_negative": sorted(
            negative_rows,
            key=lambda row: (
                -abs(float(row["train_ic"] or 0.0)),
                row["factor_id"],
            ),
        ),
        "all_raw_negative_orientation": sorted(
            raw_negative_rows,
            key=lambda row: (
                -abs(float(row["train_ic"] or 0.0)),
                row["factor_id"],
            ),
        ),
        "high_correlation_cluster_note": c["high_correlation_cluster_note"],
    }
def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    c = _constants()
    r644 = _bind_r644()
    hs300 = r644._r554()._load_hs300_returns(service)
    equal_weight = r644._r554()._load_equal_weight_returns(candidate_panel)
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    r645_payload = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
    r648b_payload = json.loads(_paths()["r648b_result"].read_text(encoding="utf-8"))

    runs: dict[str, dict[str, Any]] = {}

    def register_run(
        variant: str, window: str, cost: str, score_field: str
    ) -> dict[str, Any]:
        start, end = c["windows"][window]
        label = f"r650_{variant}_{window}_{cost}"
        print(f"R650A: running {label}", flush=True)
        run = r644._r578()._run_window(
            runtime_fixed,
            service,
            prepared_by_window[window],
            score_field=score_field,
            sizing="equal",
            start=start,
            end=end,
            cost_label=cost,
            label=label,
        )
        manifest_path = _paths()["data"] / run["formal_evidence"]["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
            raise RuntimeError(f"R650A manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R650A run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R650A run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = run["formal_evidence"]["run_id"]
        run["metrics"] = r644._r630()._run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    # === 1. Frozen 3 variants × four windows × cost ladder = 27 runs ===
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                register_run(
                    variant, window, cost, c["score_fields"][variant]
                )
    if len(runs) != 27:
        raise RuntimeError(f"R650A run count {len(runs)} != 27")

    relative: dict[str, Any] = {}
    for variant in c["variants"]:
        relative[variant] = _relative_metrics_for_variant(
            variant, runs, hs300, equal_weight
        )
    control_relative = r630["metrics"]["control_relative_metrics"]

    # === 2. Structural: EP control K6/w1.5 matches R645 9/9 ===
    structural_variant = c["structural_b_k6_variant"]
    ep_vs_r645 = _compare_run_variant(
        label="ep_control_k6_w1p5_vs_r645_published",
        variant=structural_variant,
        actual_runs=runs,
        expected_variant=r645_payload["metrics"]["variants"][
            "conditional_state_ep_b_k6_w1p5"
        ],
        actual_relative=relative[structural_variant],
        expected_relative=r645_payload["metrics"]["relative_metrics"][
            "conditional_state_ep_b_k6_w1p5"
        ],
    )
    if not ep_vs_r645["pass"]:
        raise RuntimeError(
            "R650A EP_control K6/w1.5 vs R645 structural check failed: "
            f"{ep_vs_r645['mismatches']}"
        )
    print("R650A: EP_control K6/w1.5 matches R645 9/9 bit-for-bit", flush=True)

    exit_checks = binding["score_diagnostics"][
        "all_variants_exit_period_vs_r630_conditional"
    ]
    for variant, check in exit_checks.items():
        if not check["exact_float_equal"]:
            raise RuntimeError(
                f"R650A {variant} n_active<6 vs R630 conditional mismatch: {check}"
            )
    fallback_checks = binding["score_diagnostics"]["fallback_equivalence"]
    for variant, check in fallback_checks.items():
        if float(check["max_abs_difference_vs_pure_core"]) > 1e-9:
            raise RuntimeError(
                f"R650A {variant} fallback score differs from pure core: {check}"
            )
    residual_checks = binding["score_diagnostics"]["residual_diagnostics"][
        "checks"
    ]
    for check_name, by_window in residual_checks.items():
        for window, passed in by_window.items():
            if not passed:
                raise RuntimeError(
                    f"R650A residual algorithm check failed: {check_name}/{window}"
                )
    if not binding["score_diagnostics"]["ep_dividend_rank_correlation_crosscheck"][
        "pass"
    ]:
        raise RuntimeError("R650A EP/dividend rank correlation crosscheck failed")

    static_check = _static_control_crosscheck()
    if not static_check["pass"]:
        raise RuntimeError(
            f"R650A static control crosscheck failed: {static_check['mismatches']}"
        )

    variants = {
        variant: _variant_public(variant, runs) for variant in c["variants"]
    }

    # === 3. Train-only selection over three points and BH-FDR ===
    points: list[dict[str, Any]] = []
    raw_train_2x: dict[str, dict[str, Any]] = {}
    for order, variant in enumerate(c["variants"]):
        raw_train_2x[variant] = runs[f"{variant}|train|2x"]
        points.append(
            {
                "parameter": variant,
                "params": {
                    "variant": variant,
                    **c["weight_params"][variant],
                },
                "order": order,
                "train": _metric_row(
                    runs[f"{variant}|train|2x"], "train", "2x"
                ),
                "train_3x": _metric_row(
                    runs[f"{variant}|train|3x"], "train", "3x"
                ),
                "validation": _metric_row(
                    runs[f"{variant}|validation|2x"], "validation", "2x"
                ),
                "validation_3x": _metric_row(
                    runs[f"{variant}|validation|3x"], "validation", "3x"
                ),
                "full": {
                    cost: _metric_row(
                        runs[f"{variant}|full|{cost}"], "full", cost
                    )
                    for cost in c["costs"]["full"]
                },
                "recent": {
                    cost: _metric_row(
                        runs[f"{variant}|recent|{cost}"], "recent", cost
                    )
                    for cost in c["costs"]["recent"]
                },
            }
        )
    bh_fdr = _attach_bh_fdr(points, raw_train_2x, hs300)
    selected_point = _select_primary_variant(points)
    if selected_point is None:
        raise RuntimeError("R650A no primary variant selected")
    selected_variant = str(selected_point["params"]["variant"])
    selected_relative = relative[selected_variant]
    selected_rows = {
        window: {
            cost: _metric_row(
                runs[f"{selected_variant}|{window}|{cost}"], window, cost
            )
            for cost in c["costs"][window]
        }
        for window in ("full", "train", "validation", "recent")
    }
    selection = {
        "selection_policy": "train_select_validation_confirm",
        "selection_rule": {
            "selection_window": "train",
            "selection_cost": "2x",
            "metric": "excess_sharpe_desc",
            "tie_breaker": "annual_excess_hs300_desc",
            "final_tie_breaker": "grid_order_asc",
            "bh_fdr_filter_used": False,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
        },
        "grid_size": len(points),
        "selected_parameter": selected_point["parameter"],
        "selected_variant": selected_variant,
        "selected": {
            "parameter": selected_point["parameter"],
            "params": selected_point["params"],
            "train": selected_point["train"],
            "validation": selected_point["validation"],
            "full_2x": selected_rows["full"]["2x"],
            "full_3x": selected_rows["full"]["3x"],
            "full_5x": selected_rows["full"]["5x"],
            "recent_2x": selected_rows["recent"]["2x"],
            "recent_3x": selected_rows["recent"]["3x"],
        },
        "points": [
            {
                "parameter": point["parameter"],
                "params": point["params"],
                "train_excess_sharpe": point["train"]["metrics"][
                    "excess_sharpe"
                ],
                "train_annual_excess_hs300": point["train"]["metrics"][
                    "excess_hs300_annual"
                ],
                "train_annual_return": point["train"]["stats"][
                    "annual_return"
                ],
                "train_max_drawdown": point["train"]["stats"][
                    "max_drawdown"
                ],
                "train_trade_count": point["train"]["trade_count"],
                "validation_excess_hs300_annual": point["validation"][
                    "metrics"
                ]["excess_hs300_annual"],
                "full_excess_hs300_annual": point["full"]["2x"]["metrics"][
                    "excess_hs300_annual"
                ],
                "recent_excess_hs300": point["recent"]["2x"]["metrics"][
                    "excess_hs300_annual"
                ],
                "p_value": point.get("p_value"),
                "q_value": point.get("q_value"),
                "bh_significant_q_le_0_20": point.get(
                    "bh_significant_q_le_0_20"
                ),
                "bh_significant_p_le_0_05": point.get(
                    "bh_significant_p_le_0_05"
                ),
            }
            for point in points
        ],
        "validation_confirmation": {
            "validation_excess_hs300_annual": selected_relative[
                "validation_excess_hs300_annual"
            ],
            "meets_minus_2pct_noise_floor": float(
                selected_relative["validation_excess_hs300_annual"]
            )
            >= -0.02,
            "full_beats_static13": float(
                selected_relative["excess_hs300_annual"]
            )
            > float(control_relative["excess_hs300_annual"]),
            "recent_beats_static13": float(
                selected_relative["excess_hs300_recent"]
            )
            > float(control_relative["excess_hs300_recent"]),
        },
    }

    # === 4. 14-gate evaluation: selected variant vs R630 static13 control ===
    gate = _evaluate_gate(
        runs,
        selected_variant,
        "static13_control",
        selected_relative,
        control_relative,
        hs300,
        equal_weight,
        _gate_definitions(),
    )
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    research_gate_conclusion = (
        "selected_variant_passed_all_14_checks_diagnostic_only"
        if gate["pass"]
        else "selected_variant_rejected"
    )
    mirror_gate = _mirror_gate_disclosure(
        control_relative,
        selected_relative,
        selected_variant,
        r630["metrics"]["variants"]["static_equal"],
        c,
    )

    # === 5. Deterministic moving-block bootstrap on selected real curves ===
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
        },
    }
    bootstrap_disclosure = {
        "method": "moving_block_bootstrap",
        "block_size": c["bootstrap_block"],
        "bootstrap_paths": c["bootstrap_paths"],
        "not_gated": True,
        "note": (
            "prob_positive 与其他 bootstrap 分位仅作风险披露，不要求 P>0>=90%，"
            "不单独否决变体。"
        ),
        "full_2x_by_variant": {
            variant: bootstrap_equity_curve(
                runs[f"{variant}|full|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=c["bootstrap_seeds"]["full_2x"],
            )
            for variant in c["variants"]
        },
        "selected_windows": bootstrap,
    }

    # === 6. Real generic selector diagnostic + standard parameter artifacts ===
    standard_parameter_mc_diagnostic = _standard_parameter_mc_diagnostic(
        points
    )
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r650_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": point["parameter"],
                    "train": {
                        "annual_return": point["train"]["stats"][
                            "annual_return"
                        ],
                        "max_drawdown": point["train"]["stats"][
                            "max_drawdown"
                        ],
                    },
                    "validation": {
                        "annual_return": point["validation"]["stats"][
                            "annual_return"
                        ]
                    },
                }
                for point in points
            ],
            "bootstrap": bootstrap,
        }
        parameter_artifacts = build_standard_parameter_artifacts(
            plot_payload,
            Path(raw_dir),
            prefix="r650a_ep_dividend_orthogonalization_parameter",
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
        "selected": {
            "parameter": selected_point["parameter"],
            "params": selected_point["params"],
            "train": selected_point["train"],
            "validation": selected_point["validation"],
            "recent": selected_point["recent"],
        },
        "constraints": {
            "selection_metric": "train_2x_excess_sharpe_desc",
            "tie_breaker": "train_2x_annual_excess_hs300_desc",
            "validation_confirmed": True,
            "validation_gate_passed": bool(
                float(selected_relative["validation_excess_hs300_annual"])
                >= -0.02
            ),
            "full_3x_excess_min": 0.06,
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
        standard_validation, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(
            f"R650A standard validation failed: {checked['errors']}"
        )

    # === 7. Performance / risk / orthogonalization disclosures ===
    performance = {
        variant: {
            window: {
                cost: _performance_row(
                    runs[f"{variant}|{window}|{cost}"], hs300, window, cost
                )
                for cost in costs
            }
            for window, costs in c["costs"].items()
        }
        for variant in c["variants"]
    }
    comparison = _variant_comparison_rows(relative, runs, performance, c)
    mechanism = _mechanism_classification(
        relative,
        performance,
        comparison,
        binding["score_diagnostics"],
        c,
    )
    dispositions = _variant_dispositions(
        selected_variant, bool(gate["pass"]), mechanism, c
    )
    negative_weight_candidates = _negative_weight_candidates()
    beta_alpha_comparison = {
        "window": "validation_2x",
        "method": "newey_west_hac_lag20_ols_daily_excess_on_hs300",
        "results": {
            variant: _beta_alpha_validation(
                runs[f"{variant}|validation|2x"], hs300
            )
            for variant in c["variants"]
        },
        "selected_variant": selected_variant,
        "note": (
            "每个变体独立做 NW20 beta_excess/alpha_cum 分解；不改变选参与 gate。"
        ),
    }

    # === 8. Published comparison table (disclosure only) ===
    def metric_record(values: dict[str, Any]) -> dict[str, Any]:
        validation = values.get("validation_excess_hs300_annual")
        return {
            "full_excess_hs300_annual": values.get("excess_hs300_annual"),
            "validation_excess_hs300_annual": validation,
            "recent_excess_hs300": values.get("excess_hs300_recent"),
            "excess_sharpe": values.get("excess_sharpe"),
            "downside_capture": values.get("downside_capture"),
            "upside_capture": values.get("upside_capture"),
            "validation_gap_to_noise_floor": (
                round(float(validation) - (-0.02), 10)
                if validation is not None
                else None
            ),
        }
    published_comparison = {
        "rows": [
            {"label": "R630 static13", **metric_record(control_relative)},
            {
                "label": "R630 conditional_equal",
                **metric_record(r630["metrics"]["relative_metrics"]),
            },
            {
                "label": "R645 EP K6/w1.5",
                **metric_record(
                    r645_payload["metrics"]["relative_metrics"][
                        "conditional_state_ep_b_k6_w1p5"
                    ]
                ),
            },
            {
                "label": "R648B EP K6/w1.5",
                **metric_record(
                    r648b_payload["metrics"]["relative_metrics"][
                        "conditional_state_ep_b_k6_w1p5"
                    ]
                ),
            },
            {
                "label": "R648B cash_quality",
                **metric_record(
                    r648b_payload["metrics"]["relative_metrics"][
                        "conditional_state_cash_quality_b_k6_w1p5"
                    ]
                ),
            },
            *[
                {
                    "label": f"R650A {c['factor_labels'][c['factor_by_variant'][v]]}",
                    **metric_record(relative[v]),
                }
                for v in c["variants"]
            ],
        ],
        "sources": {
            "r630_result_sha256": sha256(_paths()["r630_result"]),
            "r632b_result_sha256": sha256(_paths()["r632b_result"]),
            "r645_result_sha256": sha256(_paths()["r645_result"]),
            "r648b_result_sha256": sha256(_paths()["r648b_result"]),
        },
    }

    selected_bh = {
        "p_value": next(
            point["p_value"]
            for point in points
            if point["parameter"] == selected_variant
        ),
        "q_value": next(
            point["q_value"]
            for point in points
            if point["parameter"] == selected_variant
        ),
        "q_le_0_20": bool(
            next(
                point["bh_significant_q_le_0_20"]
                for point in points
                if point["parameter"] == selected_variant
            )
        ),
    }

    negative: list[str] = []
    if gate["failed"]:
        negative.extend(
            f"selected {selected_variant} rejected: "
            f"{row['gate']}={row['display']} ({row['gap']})"
            for row in gate["failed_details"]
        )
    else:
        negative.append(
            f"selected {selected_variant}: all 14 primary checks passed "
            "(diagnostic only)"
        )
    negative.append(
        f"EP_control K6/w1.5 matched R645 9 runs bit-for-bit: "
        f"{ep_vs_r645['pass']}"
    )
    negative.append(
        "all three variants n_active<6 matched R630 conditional score: "
        f"{all(check['exact_float_equal'] for check in exit_checks.values())}"
    )
    negative.append(
        "residual algorithm checks passed: "
        f"{all(passed for by_window in residual_checks.values() for passed in by_window.values())}"
    )
    negative.append(
        "mechanism classification: "
        f"{mechanism['category']} "
        f"(B-A validation delta={_fmt_percent(mechanism['rule_trace']['ep_residual_validation_delta_vs_ep'])}, "
        f"B max core corr={_fmt_num(mechanism['rule_trace']['ep_residual_max_core_corr'])}, "
        f"B/C replication corr={_fmt_num(mechanism['rule_trace']['dividend_ep_validation_return_corr'])})"
    )
    negative.append(
        f"EP_residual disposition: "
        f"{mechanism['ep_residual_disposition']['status']} "
        f"(retained={mechanism['ep_residual_disposition']['retained']})"
    )
    negative.append(
        f"selected BH-FDR q={selected_bh['q_value']:.10f}; "
        f"q<=0.20={selected_bh['q_le_0_20']}"
    )
    negative.append(
        "negative-IC follow-up candidates listed from R632B: "
        f"priority={len(negative_weight_candidates['priority_candidates'])}, "
        f"train+/validation-={len(negative_weight_candidates['all_train_positive_validation_negative'])}, "
        f"raw_negative_orientation={len(negative_weight_candidates['all_raw_negative_orientation'])}"
    )

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": universe,
        "coverage": coverage,
        "variants": variants,
        "relative_metrics": relative,
        "control_relative_metrics": control_relative,
        "structural_checks": {
            "ep_control_k6_w1p5_vs_r645_published": ep_vs_r645,
            "all_variants_n_active_lt6_vs_r630_conditional": exit_checks,
            "fallback_equivalence": fallback_checks,
            "residual_algorithm_checks": residual_checks,
            "ep_dividend_rank_correlation_crosscheck": binding[
                "score_diagnostics"
            ]["ep_dividend_rank_correlation_crosscheck"],
            "static13_control_r630_vs_r636": static_check,
        },
        "score_diagnostics": binding["score_diagnostics"],
        "selection": selection,
        "bh_fdr": bh_fdr,
        "gate": gate,
        "mirror_gate": mirror_gate,
        "variant_comparison": comparison,
        "beta_alpha_comparison": beta_alpha_comparison,
        "injection_core_correlation": binding["score_diagnostics"][
            "injection_core_correlation"
        ],
        "residual_diagnostics": binding["score_diagnostics"][
            "residual_diagnostics"
        ],
        "performance_diagnostics": performance,
        "bootstrap_disclosure": bootstrap_disclosure,
        "mechanism_conclusion": mechanism,
        "variant_dispositions": dispositions,
        "negative_weight_candidates": negative_weight_candidates,
        "published_comparison": published_comparison,
        "selected_bh_fdr": selected_bh,
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": standard_parameter_mc_diagnostic,
        "run_count": len(runs),
        "run_matrix": _run_matrix_document(),
        "run_manifests": [
            {
                "variant": variant,
                "window": window,
                "cost": cost,
                "run_id": runs[f"{variant}|{window}|{cost}"]["run_id"],
                "manifest_path": runs[
                    f"{variant}|{window}|{cost}"
                ]["manifest_path"],
                "manifest_sha256": runs[
                    f"{variant}|{window}|{cost}"
                ]["manifest_sha256"],
            }
            for variant in c["variants"]
            for window, costs in c["costs"].items()
            for cost in costs
        ],
        "max_avg_exposure_all_full_runs": gate[
            "max_avg_exposure_all_full_runs"
        ],
        "diagnostic_only_metrics": {
            "gated": False,
            "metrics": [
                "monthly_positive_month_share",
                "worst_month_excess",
                "bootstrap_prob_positive",
                "time_concentrated_top_day_share",
                "time_concentrated_top_month_share",
            ],
            "reason": (
                "docs/research-standard.md 第 1.1 节：月度/季度正负、最差月份、"
                "bootstrap 正收益概率与 time_concentrated 只作风险披露，"
                "不得单独否决因子或组合。"
            ),
        },
    }
    gate_results: dict[str, Any] = {
        "primary_variant": selected_variant,
        "control_variant": "static13_control",
        "selected_parameter": selected_point["parameter"],
        "selected_variant": selected_variant,
        "checks": gate["checks"],
        "failed": gate["failed"],
        "pass": gate["pass"],
        "failed_gates": gate["failed_details"],
        "gate_table": gate["table"],
        "primary_defensive_gate": gate["primary_defensive_gate"],
        "primary_symmetric_gate": gate["primary_symmetric_gate"],
        "stress_3x_excess_annual": gate["stress_3x_excess_annual"],
        "max_avg_exposure_all_full_runs": gate[
            "max_avg_exposure_all_full_runs"
        ],
        "gate_definitions": _gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "mirror_gate": mirror_gate,
        "research_gate_conclusion": research_gate_conclusion,
    }
    payload_for_md = {
        "research_id": "R650A",
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "generated_at": generated_at,
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": "R650A",
            "research_type": RESEARCH_TYPE,
            "runner": c["runner"],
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
                sha256(_paths()["r643b_result"]),
                sha256(_paths()["r644_result"]),
                sha256(_paths()["r645_result"]),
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
    published = _publish_with_retry(
        result=result,
        markdown=_render_markdown(payload_for_md),
        attachments=[
            (name, content) for name, content in attachment_bytes.items()
        ],
    )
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


def _fmt_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{float(value):+.4f}"
    return str(value)


def _render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    c = _constants()
    selected = m["selection"]["selected_variant"]
    gate = m["gate"]
    structural = m["structural_checks"]
    comparison = m["variant_comparison"]
    mechanism = m["mechanism_conclusion"]
    performance = m["performance_diagnostics"]
    diagnostic = m["diagnostic_only_metrics"]
    neg = m["negative_weight_candidates"]
    lines = [
        "# R650A — EP 相对股息率的正交化检验（增量信息还是重复价值暴露）",
        "",
        "> `diagnostic_simulation`；固定当前 HS300 成分池，非历史 PIT；survivorship bias acknowledged。纯历史截止 2026-11-05，不联网、不采集、不定时、不生成订单或 active version。",
        "",
        "## 规范依据：docs/research-standard.md 第 1.1 节",
        "",
        "- 首要目标是长期、成本后可复现地跑赢 HS300，并在可承受风险内争取较高收益；高收益候选可以伴随更高波动和回撤。",
        "- 收益优先但要求风险补偿：主看成本后年化超额、超额 Sharpe/Sortino、Calmar、盈亏比、MDD、跟踪误差与 2x/3x 表现；5x 仅作压力披露。",
        "- 月度/季度正负、最差月份、bootstrap 正收益概率和 `time_concentrated` 只作风险披露，不得单独否决因子或组合。",
        "- 负 IC 可在新预注册中反向使用；本项目以 `direction=low` 表达反向 alpha，权重仍为非负暴露预算，不得写成杠杆或做空股票。",
        "- 弱/reject/冗余不是删除理由：分别评估直接加入、反向、降权、对核心残差化、状态门控及行业内使用。EP_residual 即使收益低，只要风险改善或正交性成立，也保留为后续候选。",
        "",
        "## 结论",
        "",
    ]
    if mechanism["category"] == "incremental_information_established":
        conclusion_sentence = (
            "EP 在剥离股息率 rank 后仍保留 validation 增量信息与正交性；"
            "更接近“增量信息成立”。"
        )
    elif mechanism["category"] == "mainly_dividend_duplicate_exposure":
        conclusion_sentence = (
            "股息率重复加权与 EP 的收益/曲线高度接近，且 EP_residual 未达到"
            "增量门槛；更接近“主要是股息率重复暴露”。"
        )
    else:
        conclusion_sentence = (
            "EP_residual 的收益/风险增量与股息率复制证据相互矛盾或均不充分；"
            "本轮只能判为“无法区分”。"
        )
    lines += [
        f"- 机制分类：**`{mechanism['category']}`**。{conclusion_sentence}",
        f"- Train 2x excess Sharpe 选中：`{selected}`；14 gate：**{gate['pass']}**；研究结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        f"- EP_control 与 R645 K6/w_max=1.5 九 run 逐位一致：**{structural['ep_control_k6_w1p5_vs_r645_published']['pass']}**；mismatches={structural['ep_control_k6_w1p5_vs_r645_published']['mismatches']}。",
        f"- EP_residual 处置：`{mechanism['ep_residual_disposition']['status']}`，retained=`{mechanism['ep_residual_disposition']['retained']}`；不因收益低或月度/bootstrap 诊断自动淘汰。",
        f"- EP_residual − EP：validation 2x 年化超额差 `{_fmt_percent(mechanism['rule_trace']['ep_residual_validation_delta_vs_ep'])}`；最大核心相关 `{_fmt_num(mechanism['rule_trace']['ep_residual_max_core_corr'])}`（EP_control `{_fmt_num(mechanism['rule_trace']['ep_control_max_core_corr'])}`）。",
        f"- 股息率重复加权 vs EP：validation/full 超额绝对差 `{_fmt_percent(mechanism['rule_trace']['dividend_validation_abs_delta_vs_ep'])}` / `{_fmt_percent(mechanism['rule_trace']['dividend_full_abs_delta_vs_ep'])}`；validation 日收益相关 `{_fmt_num(mechanism['rule_trace']['dividend_ep_validation_return_corr'])}`。",
        "",
        "## 冻结设计",
        "",
        f"- 机制全部冻结为 R645 `K=6, w_max=1.5, contraction_w=0, fallback_w=0`；只替换注入因子列。",
        f"- 3 变体 × 9 run = 27 run；四窗口：full/train/validation/recent；full 2x/3x/5x，train/validation/recent 2x/3x。",
        "- A `EP_control`：`uf_ep_roe_pb` direction-adjusted rank percentile。",
        "- B `EP_residual`：逐日 rank(EP) 对 rank(dividend_yield) 带截距 OLS，残差再逐日 rank percentile；固定两步顺序，方向 high，不做 train_sign 再定向。",
        "- C `dividend_yield_reinforced`：直接用核心 `ext_alt_hs300_dividend_yield` 的 direction-adjusted rank percentile，显式重复加权对照。",
        f"- 池：R630 固定当前成分 {m['universe']['summary']['selected_count']} 只；执行：open_t+1、p10、h60、industry cap 3、stop -12%、equal sizing、无杠杆、max exposure 100%。",
        "- 选择：train 2x excess Sharpe 降序 → train annual excess 降序 → 网格顺序；validation 确认，recent/full 只披露；BH 3 点仅披露。",
        "",
        "## EP_control 逐位校验",
        "",
        "| window | cost | stats equal | trade_count equal | metrics equal |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in structural["ep_control_k6_w1p5_vs_r645_published"]["rows"]:
        lines.append(
            f"| {row['window']} | {row['cost']} | {row['stats_equal']} | "
            f"{row['trade_count_equal']} | {row['metrics_equal']} |"
        )
    lines += [
        "",
        f"- 相对指标逐位一致：`{structural['ep_control_k6_w1p5_vs_r645_published']['relative_metrics_equal']}`；不是近似，是 Python 对象/浮点逐位相等。",
        f"- 三变体 n_active<6 分数均等于 R630 conditional_equal：`{all(check['exact_float_equal'] for check in structural['all_variants_n_active_lt6_vs_r630_conditional'].values())}`；fallback 与纯 13 核心等权一致：`{all(float(check['max_abs_difference_vs_pure_core']) <= 1e-9 for check in structural['fallback_equivalence'].values())}`。",
        f"- 实时 EP/股息率 full rank 相关：`{_fmt_num(structural['ep_dividend_rank_correlation_crosscheck']['r650_live_full_mean'])}`（R632B 报告 `{_fmt_num(structural['ep_dividend_rank_correlation_crosscheck']['r632b_reported_mean'])}`，n_dates `{structural['ep_dividend_rank_correlation_crosscheck']['r650_live_full_n_dates']}`）。",
        "",
        "## 三变体主表（成本后超额）",
        "",
        "| 变体 | train 2x | validation 2x | recent 2x | full 2x | full 3x | full 5x | excess Sharpe | downside | upside |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| {row['label']} | {_fmt_percent(row['train_2x_excess'])} | "
            f"{_fmt_percent(row['validation_2x_excess'])} | "
            f"{_fmt_percent(row['recent_2x_excess'])} | "
            f"{_fmt_percent(row['full_2x_excess'])} | "
            f"{_fmt_percent(row['full_3x_excess'])} | "
            f"{_fmt_percent(row['full_5x_excess'])} | "
            f"{_fmt_num(row['excess_sharpe'])} | {_fmt_num(row['downside_capture'])} | "
            f"{_fmt_num(row['upside_capture'])} |"
        )
    lines += [
        "",
        "## 收益—风险画像（2x，validation/full）",
        "",
        "| 变体 | window | annual return | excess annual | excess Sharpe | excess Sortino | Calmar | MDD | profit factor | win rate | avg win/loss | tracking error |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        label = c["factor_labels"][c["factor_by_variant"][variant]]
        for window in ("validation", "full"):
            row = performance[variant][window]["2x"]
            lines.append(
                f"| {label} | {window} | {_fmt_percent(row.get('annual_return'))} | "
                f"{_fmt_percent(row.get('excess_hs300_annual'))} | "
                f"{_fmt_num(row.get('excess_sharpe'))} | "
                f"{_fmt_num(row.get('excess_sortino'))} | "
                f"{_fmt_num(row.get('calmar'))} | {_fmt_percent(row.get('max_drawdown'))} | "
                f"{_fmt_num(row.get('profit_factor'))} | {_fmt_percent(row.get('win_rate'))} | "
                f"{_fmt_num(row.get('avg_win_loss_ratio'))} | "
                f"{_fmt_percent(row.get('tracking_error_annual'))} |"
            )
    lines += [
        "",
        "## Train 选择与 BH（3 点 family）",
        "",
        "| 变体 | train excess Sharpe | train annual excess | validation annual excess | NW20 p | BH q | q<=0.20 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for point in m["selection"]["points"]:
        label = c["factor_labels"][c["factor_by_variant"][point["parameter"]]]
        lines.append(
            f"| {label} | {_fmt_num(point['train_excess_sharpe'])} | "
            f"{_fmt_percent(point['train_annual_excess_hs300'])} | "
            f"{_fmt_percent(point['validation_excess_hs300_annual'])} | "
            f"{point['p_value']:.8f} | {point['q_value']:.8f} | "
            f"{point['bh_significant_q_le_0_20']} |"
        )
    lines += [
        "",
        "BH 使用 train 日收益减 HS300 的 NW20 单侧正超额；不参与选择或 gate。",
        "",
        "## 选中变体 14 gate",
        "",
        "| # | gate | pass | actual | threshold |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for i, row in enumerate(gate["table"], 1):
        lines.append(
            f"| {i} | {row['check']} | {row['pass']} | {row['display']} | "
            f"{row['operator']} {row['threshold']} |"
        )
    lines += [
        "",
        f"- 失败 gate：`{gate['failed']}`；任何失败即 `rejected`，不放宽阈值。",
        "",
        "## EP_residual vs EP：收益差与风险改善",
        "",
        f"- validation 2x 年化超额差（B−A）：`{_fmt_percent(mechanism['ep_residual_vs_ep']['validation_excess_delta'])}`；full 2x 差：`{_fmt_percent(mechanism['ep_residual_vs_ep']['full_excess_delta'])}`。",
        f"- 最大核心相关（B−A）：`{_fmt_num(mechanism['ep_residual_vs_ep']['max_core_corr_delta'])}`；B 的正交化是否成立：`{mechanism['ep_residual_vs_ep']['orthogonality_improvement']}`。",
        f"- full 2x MDD 差：`{_fmt_percent(mechanism['ep_residual_vs_ep']['mdd_delta_full_2x'])}`（正值=回撤更浅）；validation tracking error 相对差：`{_fmt_num(mechanism['ep_residual_vs_ep']['tracking_error_relative_delta_validation'])}`；downside capture 差：`{_fmt_num(mechanism['ep_residual_vs_ep']['downside_capture_delta_validation'])}`；excess Sortino 差：`{_fmt_num(mechanism['ep_residual_vs_ep']['excess_sortino_delta_validation'])}`；full Calmar 差：`{_fmt_num(mechanism['ep_residual_vs_ep']['calmar_delta_full_2x'])}`。",
        f"- 风险改善：`{mechanism['ep_residual_vs_ep']['risk_improvement']}`；处置：`{mechanism['ep_residual_disposition']['status']}`，retained=`{mechanism['ep_residual_disposition']['retained']}`。",
        "",
        "## 股息率重复加权是否复制 EP 收益",
        "",
        "| window | daily 2x return corr(EP, dividend) | mean abs daily diff | annualized TE of diff | n dates |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for window, row in comparison["dividend_replication_of_ep"]["windows"].items():
        lines.append(
            f"| {window} | {_fmt_num(row.get('correlation'))} | "
            f"{_fmt_num(row.get('mean_abs_daily_return_diff'))} | "
            f"{_fmt_percent(row.get('annualized_tracking_error_return_diff'))} | "
            f"{row.get('n_dates')} |"
        )
    lines += [
        "",
        f"- 机制规则 trace：incremental=`{mechanism['rule_trace']['incremental_information']}`；duplicate=`{mechanism['rule_trace']['mainly_dividend_duplicate_exposure']}`；最终 `{mechanism['category']}`。",
        "",
        "## Validation beta / alpha（NW20）",
        "",
        "| 变体 | beta_excess | beta NW20 t | alpha_cum | alpha annualized | status |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for variant in c["variants"]:
        item = m["beta_alpha_comparison"]["results"][variant]
        beta = item.get("beta", {}) if isinstance(item, dict) else {}
        label = c["factor_labels"][c["factor_by_variant"][variant]]
        lines.append(
            f"| {label} | {_fmt_num(beta.get('beta'))} | "
            f"{_fmt_num(beta.get('beta_newey_west_t'))} | "
            f"{_fmt_percent(item.get('alpha_cum'))} | "
            f"{_fmt_percent(beta.get('alpha_annualized'))} | {item.get('status')} |"
        )
    lines += [
        "",
        "## 注入因子与 13 核心最大相关",
        "",
        "| 变体 | max abs mean daily corr | top core factor | 下一位 |",
        "| --- | ---: | --- | --- |",
    ]
    for factor_key in ("ep", "ep_residual", "dividend_yield"):
        item = m["injection_core_correlation"][factor_key]
        top = item["top"][0] if item.get("top") else {}
        second = item["top"][1] if len(item.get("top", [])) > 1 else {}
        lines.append(
            f"| {c['factor_labels'][factor_key]} | "
            f"{_fmt_num(item.get('max_abs_mean_signed'))} | "
            f"{item.get('top_factor')} | "
            f"{second.get('factor_id', 'null')} ({_fmt_num(second.get('abs_mean_signed_corr'))}) |"
        )
    lines += [
        "",
        "## full 成本阶梯（2x/3x/5x）",
        "",
        "| 变体 | cost | annual return | excess annual | excess Sharpe | MDD | Calmar | profit factor | win rate | avg win/loss |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        label = c["factor_labels"][c["factor_by_variant"][variant]]
        for cost in ("2x", "3x", "5x"):
            row = performance[variant]["full"][cost]
            lines.append(
                f"| {label} | {cost} | {_fmt_percent(row.get('annual_return'))} | "
                f"{_fmt_percent(row.get('excess_hs300_annual'))} | "
                f"{_fmt_num(row.get('excess_sharpe'))} | "
                f"{_fmt_percent(row.get('max_drawdown'))} | {_fmt_num(row.get('calmar'))} | "
                f"{_fmt_num(row.get('profit_factor'))} | {_fmt_percent(row.get('win_rate'))} | "
                f"{_fmt_num(row.get('avg_win_loss_ratio'))} |"
            )
    lines += [
        "",
        "## 月度 / bootstrap / time_concentrated（仅诊断，不设门槛）",
        "",
        f"- 诊断字段：`{diagnostic['metrics']}`；门槛：`{diagnostic['gated']}`；依据：{diagnostic['reason']}。",
        "",
        "| 变体 | full 2x positive month share | worst month | bootstrap full 2x prob_positive | top 5% days share | top 10% days share | top 1 month share |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        label = c["factor_labels"][c["factor_by_variant"][variant]]
        row = performance[variant]["full"]["2x"]
        monthly = row.get("monthly_diagnostic", {})
        concentration = row.get("time_concentration_diagnostic", {})
        bootstrap_row = m["bootstrap_disclosure"]["full_2x_by_variant"][variant]
        lines.append(
            f"| {label} | {_fmt_percent(monthly.get('positive_month_share'))} | "
            f"{_fmt_percent(monthly.get('worst_month_excess'))} | "
            f"{_fmt_num(bootstrap_row.get('prob_positive'))} | "
            f"{_fmt_num(concentration.get('top_5pct_days_share_of_positive_excess'))} | "
            f"{_fmt_num(concentration.get('top_10pct_days_share_of_positive_excess'))} | "
            f"{_fmt_num(monthly.get('top_1_month_share_of_positive_excess'))} |"
        )
    lines += [
        "",
        "## 后续负权重 / 反向研究候选（来自 R632B 冻结结果）",
        "",
        f"- 口径：{neg['method']}",
        f"- 语义：{neg['negative_weight_semantics']}",
        "",
        "| factor | category | train IC | validation IC | recent IC | full IC | max core corr | why / next |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in neg["priority_candidates"]:
        lines.append(
            f"| {row['factor_id']} | {row['category']} | "
            f"{_fmt_num(row['train_ic'])} | {_fmt_num(row['validation_ic'])} | "
            f"{_fmt_num(row['recent_ic'])} | {_fmt_num(row['full_ic'])} | "
            f"{_fmt_num(row['max_core_corr'])} | {row['reason']} `{row['suggested_action']}` |"
        )
    lines += [
        "",
        f"- 全部 train 正 / validation 负候选数：`{len(neg['all_train_positive_validation_negative'])}`；原始负向因子数（R632B orientation_sign=-1）：`{len(neg['all_raw_negative_orientation'])}`。完整清单见 result JSON。",
        f"- 高相关簇提示：{neg['high_correlation_cluster_note']}",
        "",
        "## Hash / 绑定 / 台账 / 审计",
        "",
        f"- preregistration_sha256：`{payload.get('preregistration_sha256')}`",
        f"- runner_sha256：`{payload.get('runner_sha256')}`",
        f"- EP definition fingerprint：`{m['candidate_factor_binding']['ep_factor']['definition_fingerprint']}`",
        f"- dividend definition fingerprint：`{m['candidate_factor_binding']['dividend_factor']['definition_fingerprint']}`",
        f"- catalog snapshot：`{m['candidate_factor_binding']['dividend_factor']['catalog_snapshot_sha256']}`",
        f"- residual algorithm code sha256：`{m['candidate_factor_binding']['ep_residual']['residual_algorithm_sha256']}`",
        f"- source result hashes：`{m['source_artifact_binding']}`",
        "- result.json / result.md 的 SHA-256 sidecar、ResearchLedger record id、conformance/contract 审计 exit 与测试 exit 记录在同目录交付摘要（发布后生成，避免在不可变 Markdown 中写入未发生的状态）。",
        "",
        "## 已知限制",
        "",
    ]
    for limit in payload["known_limits"]:
        lines.append(f"- {limit}")
    lines += ["", "## 负知识与结论", ""]
    for item in payload["negative_knowledge"]:
        lines.append(f"- {item}")
    lines += [
        "",
        f"- 综合结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        "- 这是固定当前成分池上的历史诊断；survivorship_bias=acknowledged、historical_pit_claim=false，不构成 active、订单、纸面目标或生产准入。晋升需要前向 OOS。",
        "",
        f"生成时间：`{payload['generated_at']}`",
        "",
    ]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R650A",
        "round": "R650A",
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
        "original_preregistration_remains_immutable": True,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    try:
        payload["attempted_preregistration_sha256"] = verify_sidecar(
            _paths()["prereg"]
        )
    except Exception:
        pass
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--design-check", action="store_true")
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
    if args.preflight:
        print(
            json.dumps(
                preflight(ROOT),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if args.design_check:
        print(
            json.dumps(
                design_check(ROOT),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R650A result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R650A failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R650A",
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"][
                    "research_gate_conclusion"
                ],
                "selected_variant": payload["gate_results"][
                    "selected_variant"
                ],
                "structural_checks": {
                    key: {
                        "pass": value.get(
                            "pass", value.get("exact_float_equal")
                        ),
                        "mismatches": value.get(
                            "mismatches", value.get("null_mismatch_rows")
                        ),
                    }
                    for key, value in payload["metrics"][
                        "structural_checks"
                    ].items()
                },
                "gate_checks": payload["gate_results"]["checks"],
                "failed": payload["gate_results"]["failed"],
                "selected_bh_fdr": payload["metrics"]["selected_bh_fdr"],
                "mechanism_conclusion": payload["metrics"][
                    "mechanism_conclusion"
                ],
                "variant_dispositions": payload["metrics"][
                    "variant_dispositions"
                ],
                "relative_metrics": {
                    variant: {
                        key: payload["metrics"]["relative_metrics"][variant][
                            key
                        ]
                        for key in (
                            "excess_hs300_annual",
                            "excess_hs300_recent",
                            "validation_excess_hs300_annual",
                            "excess_sharpe",
                            "downside_capture",
                            "upside_capture",
                        )
                    }
                    for variant in _constants()["variants"]
                },
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
