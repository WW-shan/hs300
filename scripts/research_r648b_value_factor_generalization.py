#!/usr/bin/env python3
"""R648BA：EP 阈值开关到现金质量的最小因子泛化。

纯历史 diagnostic_simulation。只比较 uf_ep_roe_pb（EP 基准）与
uf_cash_quality（现金质量）。两者共用 n_active>=6 时权重 1.5、收缩期 0、
fallback 期 0 的注入机制；每变体 9 run，共 18 run。train 2x 超额 Sharpe
选参，validation 确认，recent/full 披露。EP 必须与 R645 K6/w_max=1.5
已发布 9 run 逐位一致。不联网、不采集、不定时、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import time
import traceback
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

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
    """Bind R644 primitives to R648B constants and injection semantics."""
    module = _r644()
    module._constants = _constants
    module._weight_expr_for_variant = _weight_expr_for_variant
    module._conditional_panel = _conditional_panel
    return module


RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r648b_value_factor_generalization_preregistration.json"
)


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r648b_value_factor_generalization_result.json",
        "markdown": research / "r648b_value_factor_generalization_result.md",
        "attempt": research / "r648b_attempt1_failure.json",
        "kline": ROOT / "data" / "kline_daily_enriched",
        "v3": ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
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
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": ROOT / "scripts" / "research_r632b_untested_factor_screen.py",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_markdown": research / "r645_ep_injection_boundary_result.md",
        "r645_runner": ROOT / "scripts" / "research_r645_ep_injection_boundary.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


def _variant_grid() -> tuple[dict[str, Any], ...]:
    return tuple(
        {"variant": f"conditional_state_{factor}_b_k6_w1p5", "factor_id": factor,
         "scheme": "B", "K": 6, "w_max": 1.5, "contraction_w": 0.0}
        for factor in ("ep", "cash_quality")
    )

def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    return {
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
            row["variant"]: f"r648b_{row['variant']}_score" for row in grid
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
        "factor_by_variant": {row["variant"]: row["factor_id"] for row in grid},
        "factor_ids": {"ep": "uf_ep_roe_pb", "cash_quality": "uf_cash_quality"},
        "structural_b_k6_variant": "conditional_state_ep_b_k6_w1p5",
        "min_active_factors": 2,
        "support_threshold": 0.5,
        "ep_factor_id": "uf_ep_roe_pb",
        "ep_custom_file_sha256": "bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19",
        "ep_definition_fingerprint": "sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e",
        "expected_r645_result_sha256": "baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e",
        "cash_quality_custom_file_sha256": "8207de7153df11861cf4d763b5c12b4d087b7ee83bbb3c527a976da39c88ee67",
        "cash_quality_definition_fingerprint": "sha256:4c5ee6321450bddc1f797d483d730184bb483cd20831c5e2602e9b31f4795a5f",
        "r632b_train_ic_by_factor": {"ep": 0.037163, "cash_quality": 0.027838},
        "expected_confirmed_pairs_sha256": "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c",
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
    }


def _run_matrix_document() -> list[dict[str, str]]:
    c = _constants()
    rows = [
        {"variant": variant, "window": window, "cost": cost}
        for variant in c["variants"]
        for window, costs in c["costs"].items()
        for cost in costs
    ]
    if len(rows) != 18:
        raise RuntimeError(f"R648B run matrix must have 18 rows, got {len(rows)}")
    return rows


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
    """构造 13 核心 rank 与两个 K6/w1.5 阈值注入变体。"""
    c = _constants()
    r644 = _bind_r644()
    r578 = r644._r578()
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
    factor_fields = list(c["factor_ids"].values())
    if any(fid not in work.columns for fid in factor_fields):
        raise RuntimeError(f"R632B work panel missing candidate factor: {factor_fields}")
    rank_frame = rank_frame.join(
        work.select(["symbol", "date", *factor_fields]), on=["symbol", "date"], how="left"
    )
    if rank_frame.height != panel.height:
        raise RuntimeError("EP join changed panel row count")
    rank_frame = rank_frame.with_columns(*[
        r644._r635()._directional_percentile_expr(fid, "high").cast(pl.Float64).alias(f"_r648b_rank_{key}")
        for key, fid in c["factor_ids"].items()
    ])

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
        (numerator / denominator * 100.0).alias("_r648b_r578_score_recomputed")
    )

    comparison = (
        rank_frame.select("symbol", "date", "_r648b_r578_score_recomputed")
        .join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="full",
            coalesce=True,
        )
    )
    score_null_mismatch = comparison.filter(
        pl.col("_r648b_r578_score_recomputed").is_null()
        != pl.col("score").is_null()
    ).height
    score_max_abs_diff = float(
        comparison.select(
            (
                pl.col("_r648b_r578_score_recomputed") - pl.col("score")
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
        rank_col = pl.col(f"_r648b_rank_{factor_key}")
        nonnull = rank_col.is_not_null()
        w_expr = _weight_expr_for_variant(variant, fallback, n_active_f)
        expression = (
            (numerator + w_expr * pl.when(nonnull).then(rank_col).otherwise(0.0))
            / (denominator + w_expr * pl.when(nonnull).then(1.0).otherwise(0.0)) * 100.0
        )
        field_by_variant[variant] = field
        rank_frame = rank_frame.with_columns(
            w_expr.alias(f"_w_t_{variant}"),
            expression.alias(field),
        )

    b_k6_variant = c["structural_b_k6_variant"]
    b_k6_field = field_by_variant[b_k6_variant]
    exit_rows = rank_frame.filter(pl.col("_n_active") < 6)
    exit_comparison = exit_rows.select("symbol", "date", b_k6_field).join(
        panel.select("symbol", "date", "score"),
        on=["symbol", "date"],
        how="inner",
    )
    if exit_comparison.height != exit_rows.height:
        raise RuntimeError(
            "R648B B_K6 exit-period join row count "
            f"{exit_comparison.height} != {exit_rows.height}"
        )
    exit_null_mismatch = exit_comparison.filter(
        pl.col(b_k6_field).is_null() != pl.col("score").is_null()
    ).height
    exit_max_abs_diff = float(
        exit_comparison.select(
            (pl.col(b_k6_field) - pl.col("score")).abs().max()
        ).item()
        or 0.0
    )
    if exit_null_mismatch or exit_max_abs_diff > 1e-9:
        raise RuntimeError(
            "R648B B_K6 n_active<6 score reconstruction mismatch: "
            f"null={exit_null_mismatch}, max_abs={exit_max_abs_diff}"
        )

    out = (
        rank_frame.select(
            "symbol",
            "date",
            "_n_active",
            fallback.alias("_fallback"),
            *[f"_r648b_rank_{key}" for key in c["factor_ids"]],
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
    factor_mean_weight_by_window = {}
    factor_active_share_by_window = {}
    factor_effective_share_by_window = {}
    for window, (start, end) in c["windows"].items():
        rows = rank_frame.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        factor_mean_weight_by_window[window] = {v: round(float(rows[f"_w_t_{v}"].mean()), 10) for v in c["variants"]}
        factor_active_share_by_window[window] = {v: round(float((rows[f"_w_t_{v}"] > 0.0).sum()) / rows.height, 10) if rows.height else None for v in c["variants"]}
        factor_effective_share_by_window[window] = {v: round(float(((rows[f"_w_t_{v}"] > 0.0) & rows[f"_r648b_rank_{c['factor_by_variant'][v]}"].is_not_null()).sum()) / rows.height, 10) if rows.height else None for v in c["variants"]}
    daily_corr = rank_frame.group_by("date").agg([
        (pl.col("_r648b_rank_ep").is_not_null() & pl.col("_r648b_rank_cash_quality").is_not_null()).sum().alias("n"),
        pl.corr("_r648b_rank_ep", "_r648b_rank_cash_quality").alias("correlation"),
    ]).filter((pl.col("n") >= 30) & pl.col("correlation").is_finite()).drop_nulls()
    rank_corr = {"method": "pearson_of_directional_daily_percentiles", "pooled_rows": int(rank_frame.height),
                 "pooled_correlation": rank_frame.select(pl.corr("_r648b_rank_ep", "_r648b_rank_cash_quality")).item(),
                 "daily_cross_sectional": {"n_dates": int(daily_corr.height), "minimum_paired_cross_section": 30,
                     "mean": float(daily_corr["correlation"].mean()) if daily_corr.height else None,
                     "min": float(daily_corr["correlation"].min()) if daily_corr.height else None,
                     "max": float(daily_corr["correlation"].max()) if daily_corr.height else None}}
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
    diagnostics = {
        "core_reconstruction": core_diag,
        "r578_score_reconstruction": {
            "rows": int(comparison.height),
            "null_mismatch_rows": score_null_mismatch,
            "max_abs_difference_vs_r630_score": score_max_abs_diff,
            "exact_float_equal": score_max_abs_diff == 0.0,
        },
        "ep_k6_exit_period_vs_r630_conditional": {
            "rows": int(exit_comparison.height),
            "null_mismatch_rows": exit_null_mismatch,
            "max_abs_difference_vs_r630_score": exit_max_abs_diff,
            "exact_float_equal": exit_max_abs_diff == 0.0,
        },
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
        "extra_factor_rank_coverage": {key: {"full_rows": int(out.height), "non_null_rows": int(out[f"_r648b_rank_{key}"].is_not_null().sum())} for key in c["factor_ids"]},
        "ep_cash_quality_rank_correlation": rank_corr,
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
                "all 13 core factors weight 1; injected value factor w_t=0 "
                "(value factor fully exits in fallback)"
            ),
            "new_factors": (
                "EP/cash_quality has no pair; does not vote; w_t follows frozen K6/w1.5"
            ),
            "active_conditional": (
                "(sum of active core factor ranks + w_t * candidate rank) / "
                "(n_active + w_t)"
            ),
            "weight_functions": weight_functions,
            "primary": "train-selected among 2 variants",
            "null_ep_semantics": (
                "candidate rank null skipped from both numerator and denominator"
            ),
        },
    }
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
            raise RuntimeError(f"R648B prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R648B prepared {window} dates {preview['dates']} != "
                f"{c['expected_prepared_dates'][window]}"
            )
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R648B prepared {window} geometry/close changed")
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
        "r630": (
            p["r630_prereg"],
            p["r630_result"],
            p["r630_markdown"],
            p["r630_runner"],
        ),
        "r636": (
            p["r636_prereg"],
            p["r636_result"],
            p["r636_markdown"],
            p["r636_runner"],
        ),
        "r643b": (
            p["r643b_prereg"],
            p["r643b_result"],
            p["r643b_markdown"],
            p["r643b_runner"],
        ),
        "r644": (
            p["r644_prereg"],
            p["r644_result"],
            p["r644_markdown"],
            p["r644_runner"],
        ),
        "r632b": (
            p["r632b_prereg"],
            p["r632b_result"],
            p["r632b_markdown"],
            p["r632b_runner"],
        ),
        "r645": (
            p["r645_prereg"],
            p["r645_result"],
            p["r645_markdown"],
            p["r645_runner"],
        ),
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
    if out["r645"]["result_sha256"] != c["expected_r645_result_sha256"]:
        raise RuntimeError(
            "R645 result hash differs from the preregistered structural source: "
            f"{out['r645']['result_sha256']} != {c['expected_r645_result_sha256']}"
        )
    return out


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
    return _bind_r644()._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )


def _candidate_binding() -> dict[str, Any]:
    """复用 R632B 冻结定义与 sign=+1，不重新定向。"""
    c = _constants()
    r632 = _bind_r644()._r632b()
    r632._ensure_runtime_registry()
    bundle, definition_hash = r632.factor_definition_bundle()
    if definition_hash != "593f26e922b93eaee7b5a22e5c7544134e23520cde3cfa2f38e6b9a01059d535":
        raise RuntimeError("R632B factor definition bundle changed")
    result = json.loads(_paths()["r632b_result"].read_text(encoding="utf-8"))
    specs = r632.candidate_specs()
    rows = {}
    for key, fid in c["factor_ids"].items():
        spec = specs[fid]
        observed = result["metrics"]["factors"][fid]
        if sha256(ROOT / spec["custom_file"]) != spec["custom_file_sha256"]:
            raise RuntimeError(f"candidate custom definition changed: {fid}")
        if int(observed["orientation_sign"]) != 1 or observed["orientation_source"] != "declared_high":
            raise RuntimeError(f"candidate R632B orientation changed: {fid}")
        if observed["train_ic"] != c["r632b_train_ic_by_factor"][key]:
            raise RuntimeError(f"candidate R632B train IC changed: {fid}")
        if spec["definition_fingerprint"] != c[f"{key}_definition_fingerprint"]:
            raise RuntimeError(f"candidate fingerprint changed: {fid}")
        rows[fid] = {
            "factor_id": fid, "label": observed["label"], "kind": observed["kind"],
            "declared_direction": observed["declared_direction"],
            "frozen_orientation_sign": observed["orientation_sign"],
            "frozen_orientation_source": observed["orientation_source"],
            "evaluation_direction": "high", "definition_fingerprint": spec["definition_fingerprint"],
            "custom_file": spec["custom_file"], "custom_file_sha256": spec["custom_file_sha256"],
            "formula_text": observed["formula_text"], "members": observed["members"],
            "r632b_train_ic": observed["train_ic"],
            "r632b_train_one_sided_p": observed["rank_ic"]["train"]["one_sided_p"],
            "r632b_validation_ic": observed["validation_ic"],
            "r632b_validation_one_sided_p": observed["rank_ic"]["validation"]["one_sided_p"],
            "r632b_recent_ic": observed["recent_ic"], "r632b_full_ic": observed["full_ic"],
            "r632b_tier": observed["tier"],
        }
    return {"r632b_factor_definition_bundle_sha256": definition_hash,
            "catalog_snapshot_id": bundle.get("catalog_snapshot_id"), "factors": rows}


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R648B", "research_type": RESEARCH_TYPE,
        "question": "R645 的 EP K6/w_max=1.5 阈值开关，换为 R632B train 显著的 uf_cash_quality 后，是否也改善 validation 并通过相同门禁？",
        "hypothesis": "若效果属于一般价值因子注入而非 EP 特有，则两因子的 validation 年化超额均应 >=-2%，且各自相对 static13/conditional 的改善方向一致；否则拒绝普遍泛化声明。",
        "universe_policy": "fixed_current_constituents", "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {name: {"start": str(start), "end": str(end)} for name, (start, end) in c["windows"].items()},
        "coverage_window": {"start": str(c["coverage_start"]), "end": str(c["coverage_end"])},
        "costs": {name: list(values) for name, values in c["costs"].items()},
        "variants": list(c["variants"]), "grid_variants": list(c["grid_variants"]),
        "factor_by_variant": c["factor_by_variant"], "factor_ids": c["factor_ids"],
        "weight_params": c["weight_params"], "primary_variant": "train-selected variant",
        "control_variant_label": "R630 static_equal（static13_control）",
        "structural_reference_variant": c["structural_b_k6_variant"],
        "structural_reference": "R645 conditional_state_ep_b_k6_w1p5 published 9 runs",
        "supersedes": ["R648", "R648A"],
        "amendment_reason": "R648 fixed non-finite correlation binding; R648A fixes gate report check/threshold field access; no factor/mechanism change",
        "selection_protocol": {"selection_policy": "train_select_validation_confirm",
            "selection_window": "train", "selection_cost": "2x", "selection_metric": "excess_sharpe_desc",
            "tie_breaker": "annual_excess_hs300_desc", "final_tie_breaker": "grid_order_asc",
            "grid_variants": list(c["variants"]), "grid_size": 2, "static_control_not_in_selection": True,
            "validation_used_for_selection": False, "recent_used_for_selection": False,
            "full_used_for_selection": False, "bh_fdr_filter_used_for_selection": False},
        "statistics": {"incremental_series": "daily 2x strategy return minus HS300 return, aligned by date",
            "newey_west_lag": 20, "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_all_2_variants", "bh_q_max_reported": c["bh_q_max"],
            "bootstrap_block": 20, "bootstrap_paths": 2000},
        "run_matrix": _run_matrix_document(), "expected_run_count": 18,
        "execution": {"matching": "open_t+1", "max_positions": 10, "max_hold_days": 60,
            "industry_cap": 3, "stop_loss": -0.12, "trailing_stop": None, "position_sizing": "equal",
            "entry_score": 70, "exit_score": 40, "top_rank": 20, "cost_multiplier": 2,
            "cost_stress_multiplier": 3, "cost_warning_multiplier": 5, "leverage": "none", "max_exposure_pct": 1.0},
        "standard_validation": {"schema_version": 1, "suite_version": "v1",
            "gbm": {"status": "not_applicable", "required": False,
                "reason": "R648B 是固定当前成分池上的纯历史 diagnostic_simulation 两因子机制泛化；不产生新策略声明或 GBM 压力结论。"},
            "parameter_mc": {"status": "complete", "required": True,
                "selection_policy": "train_select_validation_confirm", "grid_size": 2,
                "recent_used_for_selection": False, "selection_metric": "train_2x_excess_sharpe_desc"}},
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
    }


def _known_limits() -> list[str]:
    return [
        "R648B 是 diagnostic_simulation：fixed_current_constituents、historical_pit_claim=false；当前成分回溯存在幸存者/选池前视偏差，不可声称历史 PIT alpha 或升级 active。",
        "283 只固定池与 R630 完全一致；四窗口、entry70/exit40/rank20/p10/cap3/h60/stop-0.12/equal/open_t+1/无杠杆及成本梯度均冻结。",
        "只比较 EP 与 uf_cash_quality；二者 K=6、w_max=1.5、收缩期 0、fallback 0。R645 的 K×w_max 网格与 contraction0.1 不在本轮，不得混入 train 选择或 BH family。",
        "两因子均由 R632B build_work_panel 同一物化管线生成；R632B 冻结 orientation_sign=+1、definition fingerprint 与 custom file hash 在收益运行前绑定。R632B cash_quality validation IC 为负的历史事实不影响本轮固定的 +1 方向。",
        "EP 变体 9 run 必须与 R645 已发布 K6/w_max=1.5 的 stats、trade_count、metrics、relative metrics 完全一致；n_active<6 分数与 R630 conditional_equal 相同，否则 fail-closed。",
        "static13_control 直接复用 R630 static_equal 9 run，并与 R636 交叉校验；不重跑控制。",
        "18 run 全部经 R578._run_window -> StrategyBacktestService.run_with_evidence；formal evidence 只作执行证据，不把 diagnostic_simulation 升格为 project_formal。",
        "train 2x excess Sharpe 唯一主选择器；validation 只确认，recent/full 只披露。14 gate 阈值逐字沿用 R578/R630，任一失败即 rejected。",
        "BH-FDR 跨 2 点，使用 train 日收益相对 HS300 的 NW20 单侧正超额；仅披露、不选参、不放宽门禁。",
        "数据截止 2026-11-05；不采集、不同步、不联网、不定时。行业历史为 R526 proxy，结论对行业分类修订敏感。",
        "full 3x >=6% 是压力门禁，5x 只披露。没有前向 OOS、订单、纸面目标或生产启用。",
    ]


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed_panel_and_prepared(root)
    return {
        "research_id": "R648B",
        "research_type": RESEARCH_TYPE,
        "variants": list(_constants()["variants"]),
        "weight_params": _constants()["weight_params"],
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "score_diagnostics": loaded["score_diagnostics"],
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "candidate_factor_binding": _candidate_binding(),
        "expected_run_count": 18,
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
        raise FileExistsError(f"R648B preregistration already exists: {paths['prereg']}")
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
    payload = {
        "schema_version": 1,
        "research_id": "R648B",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r648b_value_factor_generalization.py",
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
            "conditional_injection_semantics": loaded["score_diagnostics"][
                "gate_semantics"
            ],
            "score_semantics": {
                "core_rank_percentile": (
                    "(rank_average - 1) / max(n_non_null - 1, 1), clipped [0,1], "
                    "direction-adjusted"
                ),
                "new_factor_rank_percentile": (
                    "same formula and MIN_CROSS_SECTION=30 as R578 core factors"
                ),
                "null_semantics": (
                    "conditional vote null macro state = 0; rank nulls skipped in "
                    "weighted mean; all-null row stays null"
                ),
                "new_factors": (
                    "EP weight w_t from frozen K/w_max/contraction_w grid when rank "
                    "non-null; EP never participates in pair votes"
                ),
                "active_composite": (
                    "(sum(active core ranks) + w_t * EP rank) / (n_active + w_t); "
                    "EP null skipped from numerator and denominator"
                ),
                "fallback_composite": (
                    "w_t=0 in fallback, so (sum(13 core ranks)) / 13; EP fully exits "
                    "(pure 13 core = R630 conditional_equal)"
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
                "ep_k6_w1p5_vs_r645_published": {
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
                "ep_k6_n_active_lt6_vs_r630_conditional": {
                    "r630_result_sha256": source_binding["r630"]["result_sha256"],
                    "note": (
                        "分数级核对：n_active<6 的 EP K6/w1.5 score "
                        "必须等于 R630 conditional_equal score"
                    ),
                },
            },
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
            "R630 kline trees, v3 tree, industry hash, membership hash and 73-pair hash are bound",
            "prepared matrix symbols/dates/rows/close_sha256 and both variant score arrays are measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "R630/R632B/R645 runner, preregistration, result and markdown hashes are bound; both candidate fingerprints and files are bound",
            "EP K6/w_max=1.5 nine runs must reproduce R645 published stats/trades/metrics/relative metrics exactly",
            "EP n_active<6 scores equal R630 conditional_equal exactly; both fallback scores equal pure 13-core composite",
            "EP + cash_quality = 2 variants × four windows × 2x/3x plus full 5x = 18 runs",
            "train-only selector uses 2x excess Sharpe desc, annual excess desc, then frozen grid order; validation/recent/full/control never select",
            "R578/R630 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
            "BH-FDR is a 2-point disclosure family against positive HS300 excess; it never selects or gates a variant",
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


def _verify_binding(
    root: Path = ROOT, *, with_prepared: bool = False
) -> dict[str, Any]:
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(
        paths["prereg"].read_bytes()
    )
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != "R648B" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R648B preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R648B runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R648B prereg gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R648B universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R648B historical PIT claim must be false")
    c = _constants()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R648B variants changed")
    if prereg.parameters.get("weight_params") != c["weight_params"]:
        raise RuntimeError("R648B weight grid changed")
    universe = _bind_r644()._r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R648B fixed universe changed: {key}")
    if (
        universe["current_members"]["sha256"]
        != frozen_universe["current_members"]["sha256"]
    ):
        raise RuntimeError("R648B current_members.json changed")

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
            raise RuntimeError(f"R648B input changed: {key}")
    if (
        actual_snapshot["confirmed_pairs_sha256"]
        != c["expected_confirmed_pairs_sha256"]
    ):
        raise RuntimeError("R648B confirmed pair hash differs from requested freeze")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _bind_r644()._r630().tree_hash(
            paths["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R648B window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R648B runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R648B runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R648B published source artifact bytes changed")
    candidate_binding = _candidate_binding()
    if candidate_binding != prereg.parameters["candidate_factor_binding"]:
        raise RuntimeError("R648B candidate factor definition binding changed")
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
            raise RuntimeError("R648B prepared matrix binding mismatch")
        if (
            loaded["score_binding"]
            != prereg.parameters["prepared_matrix_binding"]["score_binding"]
        ):
            raise RuntimeError("R648B variant score binding mismatch")
        if loaded["score_diagnostics"] != prereg.parameters["score_diagnostics"]:
            raise RuntimeError("R648B score diagnostics changed")
        if (
            loaded["universe"]["selected_symbols_sha256"]
            != universe["selected_symbols_sha256"]
        ):
            raise RuntimeError("R648B fixed universe mismatch between builds")
        computed_inputs = _input_hashes(
            snapshot,
            runtime_binding,
            loaded["prepared_matrix"],
            source_binding,
            universe,
            candidate_binding,
        )
        if computed_inputs != prereg.input_hashes:
            raise RuntimeError("R648B input_hashes no longer match frozen measurement")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R648B",
        "research_type": RESEARCH_TYPE,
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
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "expected_run_count": 18,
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
            raise RuntimeError(f"R648B missing NW p-value for {variant}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = (
            round(float(q_value), 10) if q_value is not None else None
        )
        if point["q_value"] is None:
            raise RuntimeError(
                f"R648B missing BH q-value for {point['parameter']}"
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
                operation="r648b_value_factor_generalization_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R648B: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _factor_comparison_rows(
    relative: dict[str, dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    r630_control_relative: dict[str, Any],
) -> list[dict[str, Any]]:
    c = _constants()
    conditional = r630_control_relative
    # conditional_equal is attached in run_study before this function is used.
    control_conditional = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))["metrics"]["relative_metrics"]
    rows = []
    for variant in c["variants"]:
        params = c["weight_params"][variant]
        rel = relative[variant]
        rows.append({
            "variant": variant, "factor_key": c["factor_by_variant"][variant],
            "factor_id": c["factor_ids"][c["factor_by_variant"][variant]],
            "K": int(params["K"]), "w_max": float(params["w_max"]), "contraction_w": 0.0,
            "train_excess_hs300_annual": runs[f"{variant}|train|2x"]["metrics"]["excess_hs300_annual"],
            "validation_excess_hs300_annual": rel["validation_excess_hs300_annual"],
            "full_excess_hs300_annual": rel["excess_hs300_annual"], "recent_excess_hs300": rel["excess_hs300_recent"],
            "excess_sharpe": rel["excess_sharpe"], "downside_capture": rel.get("downside_capture"), "upside_capture": rel.get("upside_capture"),
            "validation_meets_minus_2pct": float(rel["validation_excess_hs300_annual"]) >= -0.02,
            "validation_gap_to_noise_floor": round(float(rel["validation_excess_hs300_annual"]) + 0.02, 10),
            "validation_delta_vs_static13": round(float(rel["validation_excess_hs300_annual"]) - float(r630_control_relative["validation_excess_hs300_annual"]), 10),
            "validation_delta_vs_r630_conditional": round(float(rel["validation_excess_hs300_annual"]) - float(control_conditional["validation_excess_hs300_annual"]), 10),
            "full_beats_static": float(rel["excess_hs300_annual"]) > float(r630_control_relative["excess_hs300_annual"]),
            "recent_beats_static": float(rel["excess_hs300_recent"]) > float(r630_control_relative["excess_hs300_recent"]),
        })
    ep, cash = rows
    generalization_supported = bool(cash["validation_meets_minus_2pct"])
    return {"rows": rows,
        "cash_quality_validation_passes_noise_floor": cash["validation_meets_minus_2pct"],
        "cash_quality_validation_improves_vs_ep": cash["validation_excess_hs300_annual"] > ep["validation_excess_hs300_annual"],
        "same_mechanism_validation_generalization_supported": generalization_supported,
        "interpretation": "cash_quality 是否泛化仅按预注册 validation >= -2% 底线判定；14 gate 只对 train 选中变体正式执行，另一个变体仅披露。",
        "delta_cash_quality_minus_ep": {key: round(float(cash[key]) - float(ep[key]), 10) for key in (
            "train_excess_hs300_annual", "validation_excess_hs300_annual", "full_excess_hs300_annual", "recent_excess_hs300")}}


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
    r643b = json.loads(_paths()["r643b_result"].read_text(encoding="utf-8"))
    r645_payload = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))

    runs: dict[str, dict[str, Any]] = {}

    def register_run(
        variant: str, window: str, cost: str, score_field: str
    ) -> dict[str, Any]:
        start, end = c["windows"][window]
        label = f"r648b_{variant}_{window}_{cost}"
        print(f"R648B: running {label}", flush=True)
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
            raise RuntimeError(f"R648B manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R648B run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R648B run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = run["formal_evidence"]["run_id"]
        run["metrics"] = r644._r630()._run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    # === 1. Frozen 2 value factors × four windows × cost ladder = 18 runs ===
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                register_run(
                    variant, window, cost, c["score_fields"][variant]
                )
    if len(runs) != 18:
        raise RuntimeError(f"R648B run count {len(runs)} != 18")

    relative: dict[str, Any] = {}
    for variant in c["variants"]:
        relative[variant] = _relative_metrics_for_variant(
            variant, runs, hs300, equal_weight
        )
    control_relative = r630["metrics"]["control_relative_metrics"]

    # === 2. Structural: EP K6/w1.5 matches R645 9/9 ===
    structural_variant = c["structural_b_k6_variant"]
    ep_vs_r645 = _compare_run_variant(
        label="ep_k6_w1p5_vs_r645_published", variant=structural_variant, actual_runs=runs,
        expected_variant=r645_payload["metrics"]["variants"]["conditional_state_ep_b_k6_w1p5"],
        actual_relative=relative[structural_variant],
        expected_relative=r645_payload["metrics"]["relative_metrics"]["conditional_state_ep_b_k6_w1p5"],
    )
    if not ep_vs_r645["pass"]:
        raise RuntimeError(f"R648B EP K6/w1.5 vs R645 structural check failed: {ep_vs_r645['mismatches']}")
    print("R648B: EP K6/w1.5 matches R645 9/9 bit-for-bit", flush=True)
    exit_check = binding["score_diagnostics"]["ep_k6_exit_period_vs_r630_conditional"]
    if not exit_check["exact_float_equal"]:
        raise RuntimeError(f"R648B EP n_active<6 vs R630 conditional mismatch: {exit_check}")

    static_check = _static_control_crosscheck()
    if not static_check["pass"]:
        raise RuntimeError(
            f"R648B static control crosscheck failed: {static_check['mismatches']}"
        )

    variants = {
        variant: _variant_public(variant, runs) for variant in c["variants"]
    }

    # === 3. Train-only selection over two points and BH-FDR ===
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
        raise RuntimeError("R648B no primary variant selected")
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
        "windows": {
            "train_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|train|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64821,
            ),
            "validation_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|validation|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64822,
            ),
            "recent_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|recent|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64824,
            ),
        },
    }

    # === 6. Real generic selector diagnostic + standard parameter artifacts ===
    standard_parameter_mc_diagnostic = _standard_parameter_mc_diagnostic(
        points
    )
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r648b_parameter_plots_") as raw_dir:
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
            prefix="r648b_value_factor_generalization_parameter",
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
            f"R648B standard validation failed: {checked['errors']}"
        )

    # === 7. Two-factor generalization and NW20 beta/alpha ===
    factor_comparison = _factor_comparison_rows(relative, runs, control_relative)
    beta_alpha_comparison = {
        "window": "validation_2x", "method": "newey_west_hac_lag20_ols_daily_excess_on_hs300",
        "results": {v: _beta_alpha_validation(runs[f"{v}|validation|2x"], hs300) for v in c["variants"]},
        "selected_variant": selected_variant,
        "note": "每个变体独立做 NW20 beta_excess/alpha_cum 分解；不改变选参与 gate。",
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
    published_comparison = {"rows": [
        {"label": "R630 static13", **metric_record(control_relative)},
        {"label": "R630 conditional_equal", **metric_record(r630["metrics"]["relative_metrics"])},
        {"label": "R645 EP K6/w1.5", **metric_record(r645_payload["metrics"]["relative_metrics"]["conditional_state_ep_b_k6_w1p5"])},
        *[{"label": f"R648B {c['factor_by_variant'][v]}", **metric_record(relative[v])} for v in c["variants"]],
    ], "sources": {"r630_result_sha256": sha256(_paths()["r630_result"]),
        "r632b_result_sha256": sha256(_paths()["r632b_result"]), "r645_result_sha256": sha256(_paths()["r645_result"])}}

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
    negative.append(f"EP K6/w_max=1.5 matched R645 9 runs bit-for-bit: {ep_vs_r645['pass']}")
    negative.append(f"EP n_active<6 matched R630 conditional score: {exit_check['exact_float_equal']}")
    negative.append(f"cash_quality validation >= -2%: {factor_comparison['cash_quality_validation_passes_noise_floor']}")
    negative.append(f"same-mechanism generalization supported: {factor_comparison['same_mechanism_validation_generalization_supported']}")
    negative.append(
        f"selected BH-FDR q={selected_bh['q_value']:.10f}; "
        f"q<=0.20={selected_bh['q_le_0_20']}"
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
            "ep_k6_w1p5_vs_r645_published": ep_vs_r645,
            "ep_k6_n_active_lt6_vs_r630_conditional": exit_check,
            "static13_control_r630_vs_r636": static_check,
        },
        "score_diagnostics": binding["score_diagnostics"],
        "selection": selection,
        "bh_fdr": bh_fdr,
        "gate": gate,
        "mirror_gate": mirror_gate,
        "factor_generalization": factor_comparison,
        "beta_alpha_comparison": beta_alpha_comparison,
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
        "research_id": "R648B",
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "generated_at": generated_at,
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": "R648B",
            "research_type": RESEARCH_TYPE,
            "runner": "scripts/research_r648b_value_factor_generalization.py",
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(_paths()["r630_result"]),
                sha256(_paths()["r636_result"]),
                sha256(_paths()["r643b_result"]),
                sha256(_paths()["r644_result"]),
                sha256(_paths()["r632b_result"]),
                sha256(_paths()["r645_result"]),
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


def _row_stats(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    return row["stats"], row["metrics"]


def _render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    c = _constants()
    selected = m["selection"]["selected_variant"]
    gate = m["gate"]
    structural = m["structural_checks"]
    general = m["factor_generalization"]
    corr = m["score_diagnostics"]["ep_cash_quality_rank_correlation"]
    lines = [
        "# R648B — EP 阈值开关到现金质量的泛化", "",
        "> `diagnostic_simulation`；固定当前成分池，非历史 PIT；survivorship bias acknowledged。纯历史截止 2026-11-05。", "",
        "## 结论", "",
        f"- Train 2x excess Sharpe 选中：`{selected}`；14 gate：**{gate['pass']}**；结论：`{payload['conclusion']}`。",
        f"- EP K6/w_max=1.5 与 R645 9 run 逐位一致：**{structural['ep_k6_w1p5_vs_r645_published']['pass']}**，mismatches={structural['ep_k6_w1p5_vs_r645_published']['mismatches']}。",
        f"- cash_quality validation >= -2%：**{general['cash_quality_validation_passes_noise_floor']}**；因此同机制向现金质量泛化：**{general['same_mechanism_validation_generalization_supported']}**。",
        f"- 正式 gate 只评价 train 选中变体；非选中变体的 validation 底线是泛化披露，不冒充完整 14-gate 通过。", "",
        "## 两因子对照", "",
        "| factor | train 2x excess | validation 2x excess | full 2x annual excess | recent 2x excess | vs static13 validation | vs R630 conditional validation | validation>=-2% |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in general["rows"]:
        lines.append(f"| {row['factor_id']} | {_fmt_percent(row['train_excess_hs300_annual'])} | {_fmt_percent(row['validation_excess_hs300_annual'])} | {_fmt_percent(row['full_excess_hs300_annual'])} | {_fmt_percent(row['recent_excess_hs300'])} | {_fmt_percent(row['validation_delta_vs_static13'])} | {_fmt_percent(row['validation_delta_vs_r630_conditional'])} | {row['validation_meets_minus_2pct']} |")
    daily = corr["daily_cross_sectional"]
    lines += ["", f"- EP/cash_quality 方向化 rank 日截面 Pearson 均值：`{daily['mean']:.8f}`（{daily['n_dates']} 日；min={daily['min']:.8f}，max={daily['max']:.8f}）；pooled={corr['pooled_correlation']:.8f}。", "",
        "## Train 选择与 BH（2 点 family）", "",
        "| factor | train excess Sharpe | train annual excess | validation annual excess | NW20 p | BH q | q<=0.20 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for point in m["selection"]["points"]:
        factor = c["factor_by_variant"][point["parameter"]]
        lines.append(f"| {factor} | {_fmt_num(point['train_excess_sharpe'])} | {_fmt_percent(point['train_annual_excess_hs300'])} | {_fmt_percent(point['validation_excess_hs300_annual'])} | {point['p_value']:.8f} | {point['q_value']:.8f} | {point['bh_significant_q_le_0_20']} |")
    lines += ["", "BH 使用 train 日收益减 HS300 的 NW20 单侧正超额；不参与选择或 gate。", "",
        "## 选中变体 14 gate", "", "| # | gate | pass | actual | threshold |", "| ---: | --- | --- | --- | --- |"]
    for i, row in enumerate(gate["table"], 1):
        lines.append(f"| {i} | {row['check']} | {row['pass']} | {row['display']} | {row['operator']} {row['threshold']} |")
    lines += ["", "## Validation beta / alpha（NW20）", "", "| factor | beta_excess | beta NW t | alpha_cum | status |", "| --- | ---: | ---: | ---: | --- |"]
    for variant, item in m["beta_alpha_comparison"]["results"].items():
        beta = item.get("beta", {})
        lines.append(f"| {c['factor_by_variant'][variant]} | {_fmt_num(beta.get('beta'))} | {_fmt_num(beta.get('beta_newey_west_t'))} | {_fmt_percent(item.get('alpha_cum'))} | {item.get('status')} |")
    lines += ["", "## 两因子 × 窗口 × 成本（18 run）", "",
        "| factor | window | cost | total return | annual return | max drawdown | excess HS300 annual | excess Sharpe | trades |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                run = m["variants"][variant][window][cost]
                st, met = run["stats"], run["metrics"]
                lines.append(f"| {c['factor_by_variant'][variant]} | {window} | {cost} | {_fmt_percent(st.get('total_return'))} | {_fmt_percent(st.get('annual_return'))} | {_fmt_percent(st.get('max_drawdown'))} | {_fmt_percent(met.get('excess_hs300_annual'))} | {_fmt_num(met.get('excess_sharpe'))} | {run['trade_count']} |")
    lines += ["", "## R632B 冻结因子属性", "", "| factor | train IC | train one-sided p | validation IC | orientation | definition fingerprint |", "| --- | ---: | ---: | ---: | --- | --- |"]
    for fid, row in m["candidate_factor_binding"]["factors"].items():
        lines.append(f"| {fid} | {row['r632b_train_ic']:.6f} | {row['r632b_train_one_sided_p']:.8f} | {row['r632b_validation_ic']:.6f} | {row['frozen_orientation_sign']:+d} ({row['frozen_orientation_source']}) | `{row['definition_fingerprint']}` |")
    lines += ["", "## 标准验证", "",
        f"- parameter_mc required=True，grid_size=2，真调 `select_standard_parameter`；diagnostic selected：`{m['standard_parameter_mc_diagnostic']['selected']}`。",
        f"- GBM required=False：{m['standard_validation']['gbm']['reason']}",
        "- moving-block bootstrap block=20、paths=2000；5x 仅成本压力披露。", "",
        "## 已发布对照", "", "| row | full annual excess | validation annual excess | recent excess | excess Sharpe |", "| --- | ---: | ---: | ---: | ---: |"]
    for row in m["published_comparison"]["rows"]:
        lines.append(f"| {row['label']} | {_fmt_percent(row['full_excess_hs300_annual'])} | {_fmt_percent(row['validation_excess_hs300_annual'])} | {_fmt_percent(row['recent_excess_hs300'])} | {_fmt_num(row['excess_sharpe'])} |")
    lines += ["", "## 已知限制", ""] + [f"- {x}" for x in payload["known_limits"]]
    lines += ["", "## 负知识与结论", ""] + [f"- {x}" for x in payload["negative_knowledge"]]
    lines += ["", "- 本轮不生成订单、不启用生产；任何通过均仅 diagnostic，晋升需要前向 OOS。", "", f"生成时间：`{payload['generated_at']}`", ""]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R648B",
        "round": "R648B",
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
        raise FileExistsError("R648B result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R648B failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R648B",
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
