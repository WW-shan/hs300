#!/usr/bin/env python3
"""R645: EP 注入机制边界（阈值 K、宽开幅度与收缩期必须退出的检验）。

纯历史 diagnostic_simulation。所有变体均为 B 阈值开关族：
n_active>=K 时 EP 权重 w_max，否则收缩期权重 contraction_w；
fallback 期（n_active<2）恒为 0。

冻结网格：K∈{5,6,7} × w_max∈{0.5,1.0,1.5}（9 变体）
+ K=6,w_max=1,contraction_w=0.1（1 个非严格退出对照）= 10 变体。
每变体 9 run（full 2x/3x/5x；train/validation/recent 各 2x/3x），共 90 run。

runner 复用 R644 的冻结测量、结构校验和门禁边界，扩展为 10 变体、train-only 选参、真实 parameter MC、90 run 与机制边界披露。
不采集、不同步、不定时、不联网、不生成订单或 active version。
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
    """Bind R644 primitives to R645 constants and injection semantics."""
    module = _r644()
    module._constants = _constants
    module._weight_expr_for_variant = _weight_expr_for_variant
    module._conditional_panel = _conditional_panel
    return module


RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r645_ep_injection_boundary_preregistration.json"
)


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r645_ep_injection_boundary_result.json",
        "markdown": research / "r645_ep_injection_boundary_result.md",
        "attempt": research / "r645_attempt1_failure.json",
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
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


def _variant_grid() -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for k in (5, 6, 7):
        for w_max in (0.5, 1.0, 1.5):
            suffix = f"w{str(w_max).replace('.', 'p')}"
            rows.append(
                {
                    "variant": f"conditional_state_ep_b_k{k}_{suffix}",
                    "scheme": "B",
                    "K": k,
                    "w_max": w_max,
                    "contraction_w": 0.0,
                }
            )
    rows.append(
        {
            "variant": "conditional_state_ep_b_k6_w1p0_contraction0p1",
            "scheme": "B",
            "K": 6,
            "w_max": 1.0,
            "contraction_w": 0.1,
        }
    )
    return tuple(rows)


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
        "grid_variants": variants[:-1],
        "variants": variants,
        "score_fields": {
            row["variant"]: f"r645_{row['variant']}_score" for row in grid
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
        "heatmap_w_max": (0.5, 1.0, 1.5),
        "structural_b_k6_variant": "conditional_state_ep_b_k6_w1p0",
        "contraction_control_variant": "conditional_state_ep_b_k6_w1p0_contraction0p1",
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


def _run_matrix_document() -> list[dict[str, str]]:
    c = _constants()
    rows = [
        {"variant": variant, "window": window, "cost": cost}
        for variant in c["variants"]
        for window, costs in c["costs"].items()
        for cost in costs
    ]
    if len(rows) != 90:
        raise RuntimeError(f"R645 run matrix must have 90 rows, got {len(rows)}")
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
    """构造 13 核心 rank 与 10 个 B 阈值注入变体的 EP score。"""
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
        .alias("_r645_rank_ep")
    )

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
        (numerator / denominator * 100.0).alias("_r645_r578_score_recomputed")
    )

    comparison = (
        rank_frame.select("symbol", "date", "_r645_r578_score_recomputed")
        .join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="full",
            coalesce=True,
        )
    )
    score_null_mismatch = comparison.filter(
        pl.col("_r645_r578_score_recomputed").is_null()
        != pl.col("score").is_null()
    ).height
    score_max_abs_diff = float(
        comparison.select(
            (
                pl.col("_r645_r578_score_recomputed") - pl.col("score")
            ).abs().max()
        ).item()
        or 0.0
    )
    if score_null_mismatch or score_max_abs_diff > 1e-9:
        raise RuntimeError(
            "R578 conditional score reconstruction mismatch: "
            f"null={score_null_mismatch}, max_abs={score_max_abs_diff}"
        )

    ep_not_null = pl.col("_r645_rank_ep").is_not_null()
    weighted_ep_numerator = (
        pl.when(ep_not_null).then(pl.col("_r645_rank_ep")).otherwise(0.0)
    )
    weighted_ep_denominator = pl.when(ep_not_null).then(1.0).otherwise(0.0)
    n_active_f = pl.col("_n_active").cast(pl.Float64)

    field_by_variant: dict[str, str] = {}
    for variant in c["variants"]:
        field = c["score_fields"][variant]
        w_expr = _weight_expr_for_variant(variant, fallback, n_active_f)
        expression = (
            (numerator + w_expr * weighted_ep_numerator)
            / (denominator + w_expr * weighted_ep_denominator)
            * 100.0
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
            "R645 B_K6 exit-period join row count "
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
            "R645 B_K6 n_active<6 score reconstruction mismatch: "
            f"null={exit_null_mismatch}, max_abs={exit_max_abs_diff}"
        )

    contraction_variant = c["contraction_control_variant"]
    contraction_field = field_by_variant[contraction_variant]
    same_regime = fallback | (pl.col("_n_active") >= 6)
    same_regime_rows = rank_frame.filter(same_regime)
    same_regime_diff = float(
        same_regime_rows.select(
            (pl.col(b_k6_field) - pl.col(contraction_field)).abs().max()
        ).item()
        or 0.0
    )
    if same_regime_diff > 1e-9:
        raise RuntimeError(
            f"R645 contraction control changed wide-open/fallback score: {same_regime_diff}"
        )
    contraction_rows = rank_frame.filter(
        (~fallback) & (pl.col("_n_active") < 6)
    )
    contraction_diff = float(
        contraction_rows.select(
            (pl.col(b_k6_field) - pl.col(contraction_field)).abs().max()
        ).item()
        or 0.0
    )
    contraction_changed_rows = int(
        contraction_rows.select(
            (
                (pl.col(b_k6_field) - pl.col(contraction_field)).abs() > 1e-9
            ).sum()
        ).item()
    )
    contraction_ep_nonnull_rows = int(
        contraction_rows.select(
            pl.col("_r645_rank_ep").is_not_null().sum()
        ).item()
    )

    out = (
        rank_frame.select(
            "symbol",
            "date",
            "_n_active",
            fallback.alias("_fallback"),
            "_r645_rank_ep",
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
    ep_mean_weight_by_window: dict[str, Any] = {}
    ep_active_share_by_window: dict[str, Any] = {}
    ep_effective_share_by_window: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        wrows = rank_frame.filter(
            (pl.col("date") >= start) & (pl.col("date") <= end)
        )
        row_count = int(wrows.height)
        ep_mean_weight_by_window[window] = {
            variant: round(float(wrows[f"_w_t_{variant}"].mean()), 10)
            for variant in c["variants"]
        }
        ep_active_share_by_window[window] = {
            variant: round(
                float((wrows[f"_w_t_{variant}"] > 0.0).sum()) / row_count, 10
            )
            if row_count
            else None
            for variant in c["variants"]
        }
        ep_effective_share_by_window[window] = {
            variant: round(
                float(
                    (
                        (wrows[f"_w_t_{variant}"] > 0.0)
                        & wrows["_r645_rank_ep"].is_not_null()
                    ).sum()
                )
                / row_count,
                10,
            )
            if row_count
            else None
            for variant in c["variants"]
        }

    threshold_open_share_by_k: dict[str, Any] = {}
    for k in (5, 6, 7):
        threshold_open_share_by_k[str(k)] = {}
        for window, (start, end) in c["windows"].items():
            rows = rank_frame.filter(
                (pl.col("date") >= start) & (pl.col("date") <= end)
            )
            threshold_open_share_by_k[str(k)][window] = {
                "wide_open_share": (
                    round(float((rows["_n_active"] >= k).sum()) / rows.height, 10)
                    if rows.height
                    else None
                ),
                "wide_open_ep_effective_share": (
                    round(
                        float(
                            (
                                (rows["_n_active"] >= k)
                                & rows["_r645_rank_ep"].is_not_null()
                            ).sum()
                        )
                        / rows.height,
                        10,
                    )
                    if rows.height
                    else None
                ),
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
        "b_k6_exit_period_vs_r630_conditional": {
            "rows": int(exit_comparison.height),
            "null_mismatch_rows": exit_null_mismatch,
            "max_abs_difference_vs_r630_score": exit_max_abs_diff,
            "exact_float_equal": exit_max_abs_diff == 0.0,
        },
        "contraction_control_score_equivalence": {
            "wide_open_and_fallback_rows": int(same_regime_rows.height),
            "max_abs_difference_wide_open_or_fallback": same_regime_diff,
            "exact_float_equal_wide_open_or_fallback": same_regime_diff == 0.0,
            "contraction_rows": int(contraction_rows.height),
            "contraction_ep_nonnull_rows": contraction_ep_nonnull_rows,
            "contraction_changed_rows_vs_zero": contraction_changed_rows,
            "contraction_max_abs_difference_vs_zero": contraction_diff,
        },
        "active_factor_distribution": active_distribution,
        "validation_active_distribution": validation_active_distribution,
        "ep_mean_weight_by_window": ep_mean_weight_by_window,
        "ep_active_share_by_window": ep_active_share_by_window,
        "ep_effective_share_by_window": ep_effective_share_by_window,
        "threshold_open_share_by_k": threshold_open_share_by_k,
        "fallback_by_window": fallback_by_window,
        "fallback_equivalence": fallback_equivalence,
        "weight_score_coverage": {
            variant: coverage(field_by_variant[variant])
            for variant in c["variants"]
        },
        "extra_factor_rank_coverage": {
            "ep": {
                "full_rows": int(out.height),
                "non_null_rows": int(
                    rank_frame["_r645_rank_ep"].is_not_null().sum()
                ),
            }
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
                "all 13 core factors weight 1; EP weight w_t=0 "
                "(EP fully exits in fallback)"
            ),
            "new_factors": (
                "EP has no pair; does not vote; w_t follows the frozen "
                "K/w_max/contraction_w grid when rank non-null"
            ),
            "active_conditional": (
                "(sum of active core factor ranks + w_t * EP rank) / "
                "(n_active + w_t)"
            ),
            "weight_functions": weight_functions,
            "primary": "train-selected among all 10 variants",
            "null_ep_semantics": (
                "EP rank null skipped from both numerator and denominator"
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
            raise RuntimeError(f"R645 prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R645 prepared {window} dates {preview['dates']} != "
                f"{c['expected_prepared_dates'][window]}"
            )
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R645 prepared {window} geometry/close changed")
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
    if out["r644"]["result_sha256"] != c["expected_r644_result_sha256"]:
        raise RuntimeError(
            "R644 result hash differs from the preregistered structural source: "
            f"{out['r644']['result_sha256']} != {c['expected_r644_result_sha256']}"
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
    return _bind_r644()._candidate_binding()


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R645",
        "research_type": RESEARCH_TYPE,
        "question": (
            "B_K6（n_active>=6 时 EP 权重 1，否则 0）在 validation +0.27% 并过 14 gate，"
            "而线性缩放与常开权重失败。该“全有或全无”边界是否稳健？w_max 幅度"
            "（0.5/1.0/1.5）、阈值 K（5/6/7）与收缩期严格 0（对照 0.1）分别把机制"
            "边界推到哪里？"
        ),
        "hypothesis": (
            "若 EP alpha 只在门控宽开时有效，则阈值族应有可见 K 边界，w_max 在宽开区"
            "不应反转符号；若防御依赖收缩期完全退出，则 K=6/w_max=1/contraction_w=0.1 "
            "应在 validation 与回撤/捕获率上明显劣于严格 0。反例将优先解释为 EP 有效"
            "但不属于“必须完全退出”，而不是放宽 gate。"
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
        "heatmap_w_max": list(c["heatmap_w_max"]),
        "weight_params": {
            variant: params for variant, params in c["weight_params"].items()
        },
        "primary_variant": "train-selected variant",
        "control_variant_label": "R630 static_equal（static13_control）",
        "structural_reference_variant": c["structural_b_k6_variant"],
        "contraction_control_variant": c["contraction_control_variant"],
        "selection_protocol": {
            "selection_policy": "train_select_validation_confirm",
            "selection_window": "train",
            "selection_cost": "2x",
            "selection_metric": "excess_sharpe_desc",
            "tie_breaker": "annual_excess_hs300_desc",
            "final_tie_breaker": "grid_order_asc",
            "grid_variants": list(c["variants"]),
            "grid_size": len(c["variants"]),
            "contraction_control_used_for_selection": True,
            "static_control_not_in_selection": True,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_filter_used_for_selection": False,
        },
        "statistics": {
            "incremental_series": "daily 2x strategy return minus HS300 return, aligned by date",
            "newey_west_lag": c["nw_lag"],
            "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_all_10_variants",
            "bh_q_max_reported": c["bh_q_max"],
            "bootstrap_block": c["bootstrap_block"],
            "bootstrap_paths": c["bootstrap_paths"],
        },
        "run_matrix": _run_matrix_document(),
        "expected_run_count": 90,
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
                    "R645 是纯历史固定当前成分池 diagnostic_simulation 机制边界研究，"
                    "不产生新策略声明或 GBM 压力结论。"
                ),
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": len(c["variants"]),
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
        (
            "R645 是 diagnostic_simulation：universe_policy=fixed_current_constituents、"
            "historical_pit_claim=false；用当前 300 成分回溯 2022-2026 历史，存在明确"
            "选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。"
        ),
        (
            "固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）"
            "kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值。"
        ),
        (
            "R578 的真实 conditional 语义是逐核心因子的二元选择门控；support>=0.5 "
            "的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。"
        ),
        (
            "所有 10 变体均属 B 阈值开关族：n_active>=K 时 EP 权重 w_max，否则 contraction_w；"
            "fallback 期恒为 0。9 个主网格变体 contraction_w=0；唯一对照为 K=6/w_max=1/"
            "contraction_w=0.1。"
        ),
        (
            "K∈{5,6,7} × w_max∈{0.5,1.0,1.5} 与 contraction_w=0.1 对照共同进入 train-only "
            "选参和 10 点 BH-FDR family；不得在 validation/recent/full 后改网格或排除不利点。"
        ),
        (
            "EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., "
            "direction=high/sign=+1；R578 73-pair hash=913e4a6b...；均不重新定向或调参。"
        ),
        (
            "结构校验：K=6/w_max=1/contraction_w=0 的 9 run 必须与 R644 已发布 B_K6 "
            "逐位一致；该变体在 n_active<6 的 score 必须与 R630 conditional_equal "
            "逐位一致（分数级核对）；收缩期 0.1 对照在 n_active>=6 与 fallback 区间必须"
            "与严格 0 分数逐位一致。任一不一致即 fail-closed。"
        ),
        (
            "static13_control 直接采用 R630 static_equal 已发布 9 run，并与 R636 已验证 "
            "static13_control 9 run 逐位交叉核对；本 runner 不重跑 static13 控制。"
        ),
        (
            "所有 90 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence "
            "+ require_formal_evidence；研究类型仍是 diagnostic_simulation，formal_evidence "
            "不作为 project_formal 准入声明。"
        ),
        (
            "Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史"
            "来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。"
        ),
        (
            "3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、"
            "max_exposure<=100%。"
        ),
        (
            "BH-FDR 在本轮 10 点 family 内以 HS300 日收益为单侧正超额零假设；仅用于统计"
            "披露，不参与 train 选参、不放宽 14 gate。"
        ),
        (
            "结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标"
            "或生产启用。晋升需要前向 OOS。"
        ),
    ]


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed_panel_and_prepared(root)
    return {
        "research_id": "R645",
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
        "expected_run_count": 90,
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
        raise FileExistsError(f"R645 preregistration already exists: {paths['prereg']}")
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
        "research_id": "R645",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r645_ep_injection_boundary.py",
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
                "b_k6_w1_vs_r644_published_b_k6": {
                    "r644_result_sha256": source_binding["r644"]["result_sha256"],
                    "variant": c["structural_b_k6_variant"],
                    "required_run_count": 9,
                    "required_fields": [
                        "stats",
                        "trade_count",
                        "metrics",
                        "relative_metrics",
                    ],
                    "required_numbers": {
                        "full_2x_excess_hs300_annual": 0.16381958,
                        "validation_2x_excess_hs300_annual": 0.00273556,
                        "recent_2x_excess_hs300": 0.09314222,
                    },
                },
                "b_k6_n_active_lt6_vs_r630_conditional": {
                    "r630_result_sha256": source_binding["r630"]["result_sha256"],
                    "note": (
                        "分数级核对：n_active<6 的日子严格 0 变体 B_K6 score "
                        "必须等于 R630 conditional_equal score"
                    ),
                },
                "contraction_control_wide_open_and_fallback_equivalence": {
                    "note": (
                        "K=6/w_max=1/contraction_w=0.1 在 n_active>=6 与 fallback "
                        "区间必须与严格 0 变体 score 逐位一致；收缩区间的差异是"
                        "待检验对象，不作结构失败。"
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
            (
                "universe_policy=fixed_current_constituents and "
                "historical_pit_claim=false are fixed before any return run"
            ),
            (
                "fixed pool = R630 current_members.json 300 ∩ train "
                "2022-01-05..2024-12-31 coverage >=95% (725 sessions)"
            ),
            (
                "fixed pool selected symbols, coverage table, exclusion list and "
                "all three SHA-256 are frozen"
            ),
            (
                "R630 full/window kline trees, v3 tree, industry hash, membership "
                "hash and 73-pair hash are bound"
            ),
            (
                "prepared matrix symbols/dates/rows/close_sha256 and all ten variant "
                "score arrays are measured before any return run"
            ),
            (
                "runtime per-file code_sha256 and full code bundle are bound before "
                "any return run"
            ),
            (
                "R630/R643B/R644 runner, preregistration and result hashes are bound; "
                "EP definition custom file and fingerprint are bound"
            ),
            (
                "K=6/w_max=1/contraction_w=0 nine runs must reproduce R644 published "
                "B_K6 numbers bit-for-bit (primary structural confirmation)"
            ),
            (
                "strict-zero K=6 score on n_active<6 equals R630 conditional_equal "
                "score exactly; contraction 0.1 equals strict zero outside the "
                "contraction regime"
            ),
            (
                "K∈{5,6,7} × w_max∈{0.5,1.0,1.5} plus contraction 0.1 = 10 variants "
                "× four windows × 2x/3x plus full 5x = 90 runs"
            ),
            (
                "train-only selector uses 2x excess Sharpe desc, then annual excess "
                "desc, then frozen grid order asc; recent/full/control never select"
            ),
            (
                "R578/R630 14 admission checks / 15 gate keys are copied verbatim; "
                "no threshold relaxation"
            ),
            (
                "BH-FDR is a 10-point disclosure family against positive HS300 excess; "
                "it never selects or gates a variant"
            ),
            (
                "pure historical data only, cutoff 2026-11-05; no forward collection, "
                "sync, scheduler or network"
            ),
            (
                "output_policy all false/null; no orders, paper target or active version"
            ),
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
    if prereg.research_id != "R645" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R645 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R645 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R645 prereg gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R645 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R645 historical PIT claim must be false")
    c = _constants()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R645 variants changed")
    if prereg.parameters.get("weight_params") != c["weight_params"]:
        raise RuntimeError("R645 weight grid changed")
    universe = _bind_r644()._r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R645 fixed universe changed: {key}")
    if (
        universe["current_members"]["sha256"]
        != frozen_universe["current_members"]["sha256"]
    ):
        raise RuntimeError("R645 current_members.json changed")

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
            raise RuntimeError(f"R645 input changed: {key}")
    if (
        actual_snapshot["confirmed_pairs_sha256"]
        != c["expected_confirmed_pairs_sha256"]
    ):
        raise RuntimeError("R645 confirmed pair hash differs from requested freeze")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _bind_r644()._r630().tree_hash(
            paths["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R645 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R645 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R645 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R645 published source artifact bytes changed")
    candidate_binding = _candidate_binding()
    if candidate_binding != prereg.parameters["candidate_factor_binding"]:
        raise RuntimeError("R645 candidate factor definition binding changed")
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
            raise RuntimeError("R645 prepared matrix binding mismatch")
        if (
            loaded["score_binding"]
            != prereg.parameters["prepared_matrix_binding"]["score_binding"]
        ):
            raise RuntimeError("R645 variant score binding mismatch")
        if loaded["score_diagnostics"] != prereg.parameters["score_diagnostics"]:
            raise RuntimeError("R645 score diagnostics changed")
        if (
            loaded["universe"]["selected_symbols_sha256"]
            != universe["selected_symbols_sha256"]
        ):
            raise RuntimeError("R645 fixed universe mismatch between builds")
        computed_inputs = _input_hashes(
            snapshot,
            runtime_binding,
            loaded["prepared_matrix"],
            source_binding,
            universe,
            candidate_binding,
        )
        if computed_inputs != prereg.input_hashes:
            raise RuntimeError("R645 input_hashes no longer match frozen measurement")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R645",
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
        "expected_run_count": 90,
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
            raise RuntimeError(f"R645 missing NW p-value for {variant}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = (
            round(float(q_value), 10) if q_value is not None else None
        )
        if point["q_value"] is None:
            raise RuntimeError(
                f"R645 missing BH q-value for {point['parameter']}"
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
                operation="r645_ep_injection_boundary_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R645: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _heatmap_rows(
    relative: dict[str, dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    r630_control_relative: dict[str, Any],
) -> list[dict[str, Any]]:
    c = _constants()
    rows: list[dict[str, Any]] = []
    for variant in c["grid_variants"]:
        params = c["weight_params"][variant]
        rel = relative[variant]
        rows.append(
            {
                "K": int(params["K"]),
                "w_max": float(params["w_max"]),
                "contraction_w": float(params["contraction_w"]),
                "variant": variant,
                "train_excess_hs300_annual": runs[
                    f"{variant}|train|2x"
                ]["metrics"]["excess_hs300_annual"],
                "validation_excess_hs300_annual": rel[
                    "validation_excess_hs300_annual"
                ],
                "full_excess_hs300_annual": rel["excess_hs300_annual"],
                "recent_excess_hs300": rel["excess_hs300_recent"],
                "excess_sharpe": rel["excess_sharpe"],
                "downside_capture": rel.get("downside_capture"),
                "upside_capture": rel.get("upside_capture"),
                "validation_meets_minus_2pct": (
                    float(rel["validation_excess_hs300_annual"]) >= -0.02
                ),
                "full_beats_static": (
                    float(rel["excess_hs300_annual"])
                    > float(r630_control_relative["excess_hs300_annual"])
                ),
                "recent_beats_static": (
                    float(rel["excess_hs300_recent"])
                    > float(r630_control_relative["excess_hs300_recent"])
                ),
            }
        )
    return rows


def _contraction_comparison(
    relative: dict[str, dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    score_diagnostics: dict[str, Any],
    hs300: dict[str, float],
    r630_control_relative: dict[str, Any],
) -> dict[str, Any]:
    c = _constants()
    strict = c["structural_b_k6_variant"]
    contraction = c["contraction_control_variant"]
    rows: list[dict[str, Any]] = []
    for window, costs in c["costs"].items():
        for cost in costs:
            strict_run = runs[f"{strict}|{window}|{cost}"]
            contraction_run = runs[f"{contraction}|{window}|{cost}"]
            strict_metrics = strict_run["metrics"]
            contraction_metrics = contraction_run["metrics"]
            rows.append(
                {
                    "window": window,
                    "cost": cost,
                    "strict_zero": {
                        "total_return": strict_run["stats"].get("total_return"),
                        "annual_return": strict_run["stats"].get("annual_return"),
                        "max_drawdown": strict_run["stats"].get("max_drawdown"),
                        "excess_hs300_annual": strict_metrics.get(
                            "excess_hs300_annual"
                        ),
                    },
                    "contraction_0p1": {
                        "total_return": contraction_run["stats"].get(
                            "total_return"
                        ),
                        "annual_return": contraction_run["stats"].get(
                            "annual_return"
                        ),
                        "max_drawdown": contraction_run["stats"].get(
                            "max_drawdown"
                        ),
                        "excess_hs300_annual": contraction_metrics.get(
                            "excess_hs300_annual"
                        ),
                    },
                    "delta_excess_hs300_annual": (
                        round(
                            float(contraction_metrics["excess_hs300_annual"])
                            - float(strict_metrics["excess_hs300_annual"]),
                            10,
                        )
                        if contraction_metrics.get("excess_hs300_annual")
                        is not None
                        and strict_metrics.get("excess_hs300_annual") is not None
                        else None
                    ),
                }
            )
    strict_rel = relative[strict]
    contraction_rel = relative[contraction]
    strict_beta = _beta_alpha_validation(
        runs[f"{strict}|validation|2x"], hs300
    )
    contraction_beta = _beta_alpha_validation(
        runs[f"{contraction}|validation|2x"], hs300
    )
    strict_viable = (
        float(strict_rel["validation_excess_hs300_annual"]) >= -0.02
        and float(strict_rel["excess_hs300_annual"])
        > float(r630_control_relative["excess_hs300_annual"])
        and float(strict_rel["excess_hs300_recent"])
        > float(r630_control_relative["excess_hs300_recent"])
    )
    contraction_viable = (
        float(contraction_rel["validation_excess_hs300_annual"]) >= -0.02
        and float(contraction_rel["excess_hs300_annual"])
        > float(r630_control_relative["excess_hs300_annual"])
        and float(contraction_rel["excess_hs300_recent"])
        > float(r630_control_relative["excess_hs300_recent"])
    )
    validation_delta = float(
        contraction_rel["validation_excess_hs300_annual"]
    ) - float(strict_rel["validation_excess_hs300_annual"])
    full_delta = float(contraction_rel["excess_hs300_annual"]) - float(
        strict_rel["excess_hs300_annual"]
    )
    recent_delta = float(contraction_rel["excess_hs300_recent"]) - float(
        strict_rel["excess_hs300_recent"]
    )
    if contraction_viable:
        note = (
            "收缩期 0.1 对照仍满足 validation>=-2% 且 full/recent 同时超 static13；"
            "本轮不支持“收缩期必须严格 0”。"
        )
    elif not strict_viable:
        note = (
            "严格 0 变体自身也未同时满足三项机制基线，无法把失败归因于收缩期非零；"
            "需报告为不可识别。"
        )
    else:
        note = (
            "严格 0 满足三项机制基线而收缩期 0.1 不满足；证据与“收缩期非零稀释防御”"
            "一致，但这是历史诊断，不构成普遍因果必然性。"
        )
    return {
        "strict_zero_variant": strict,
        "contraction_0p1_variant": contraction,
        "rows": rows,
        "validation_2x_delta_contraction_minus_strict": round(
            validation_delta, 10
        ),
        "full_2x_delta_contraction_minus_strict": round(full_delta, 10),
        "recent_2x_delta_contraction_minus_strict": round(recent_delta, 10),
        "strict_zero_mechanism_baseline": {
            "validation_ge_minus_2pct": float(
                strict_rel["validation_excess_hs300_annual"]
            )
            >= -0.02,
            "full_beats_static": float(strict_rel["excess_hs300_annual"])
            > float(r630_control_relative["excess_hs300_annual"]),
            "recent_beats_static": float(strict_rel["excess_hs300_recent"])
            > float(r630_control_relative["excess_hs300_recent"]),
            "all_three": strict_viable,
        },
        "contraction_0p1_mechanism_baseline": {
            "validation_ge_minus_2pct": float(
                contraction_rel["validation_excess_hs300_annual"]
            )
            >= -0.02,
            "full_beats_static": float(contraction_rel["excess_hs300_annual"])
            > float(r630_control_relative["excess_hs300_annual"]),
            "recent_beats_static": float(contraction_rel["excess_hs300_recent"])
            > float(r630_control_relative["excess_hs300_recent"]),
            "all_three": contraction_viable,
        },
        "beta_alpha_validation_2x": {
            "strict_zero": strict_beta,
            "contraction_0p1": contraction_beta,
            "alpha_cum_delta": (
                round(
                    float(contraction_beta["alpha_cum"])
                    - float(strict_beta["alpha_cum"]),
                    10,
                )
                if contraction_beta.get("status") == "ok"
                and strict_beta.get("status") == "ok"
                else None
            ),
            "beta_excess_delta": (
                round(
                    float(contraction_beta["beta"]["beta"])
                    - float(strict_beta["beta"]["beta"]),
                    10,
                )
                if contraction_beta.get("status") == "ok"
                and strict_beta.get("status") == "ok"
                else None
            ),
        },
        "score_effect": score_diagnostics[
            "contraction_control_score_equivalence"
        ],
        "evidence_note": note,
    }


def _mechanism_boundary(
    heat_rows: list[dict[str, Any]],
    contraction: dict[str, Any],
) -> dict[str, Any]:
    by_k: dict[str, dict[str, Any]] = {}
    for k in (5, 6, 7):
        rows = sorted(
            [row for row in heat_rows if int(row["K"]) == k],
            key=lambda row: float(row["w_max"]),
        )
        by_k[str(k)] = {
            "rows": rows,
            "validation_range": round(
                max(float(row["validation_excess_hs300_annual"]) for row in rows)
                - min(float(row["validation_excess_hs300_annual"]) for row in rows),
                10,
            ),
            "validation_signs": sorted(
                {
                    "positive"
                    if float(row["validation_excess_hs300_annual"]) > 0
                    else "nonpositive"
                    for row in rows
                }
            ),
            "viable_w_max": [
                float(row["w_max"]) for row in rows if row["all_three_viable"]
            ]
            if any("all_three_viable" in row for row in rows)
            else [
                float(row["w_max"])
                for row in rows
                if row["validation_meets_minus_2pct"]
                and row["full_beats_static"]
                and row["recent_beats_static"]
            ],
        }
    for row in heat_rows:
        row["all_three_viable"] = (
            bool(row["validation_meets_minus_2pct"])
            and bool(row["full_beats_static"])
            and bool(row["recent_beats_static"])
        )
    for k, item in by_k.items():
        item["viable_w_max"] = [
            float(row["w_max"]) for row in item["rows"] if row["all_three_viable"]
        ]
        item["any_all_three_viable"] = bool(item["viable_w_max"])
    viable_cells = [
        f"K={row['K']},w={row['w_max']}"
        for row in heat_rows
        if row["all_three_viable"]
    ]
    sign_flip = any(
        bool(item["validation_signs"])
        and item["validation_signs"]
        != (["positive"] if item["validation_signs"] == ["positive"] else item["validation_signs"])
        for item in by_k.values()
    )
    sign_flip = any(
        "positive" in item["validation_signs"]
        and "nonpositive" in item["validation_signs"]
        for item in by_k.values()
    )
    max_validation_spread_across_w = max(
        float(item["validation_range"]) for item in by_k.values()
    )
    if sign_flip:
        w_max_note = (
            "同一 K 内 w_max 0.5/1/1.5 的 validation 出现正/非正翻转，"
            "说明宽开幅度会改变 validation 符号。"
        )
    elif max_validation_spread_across_w >= 0.005:
        w_max_note = (
            "同一 K 内 w_max 0.5/1/1.5 未见 validation 符号翻转，但数值跨度"
            f"达到 {max_validation_spread_across_w:.2%}；幅度有经济量级影响。"
        )
    else:
        w_max_note = (
            "同一 K 内 w_max 0.5/1/1.5 未见 validation 符号翻转，数值跨度"
            f"为 {max_validation_spread_across_w:.2%}；本轮幅度影响有限。"
        )
    return {
        "heat_rows": heat_rows,
        "by_K": by_k,
        "viable_cells_all_three_baselines": viable_cells,
        "w_max_effect_note": w_max_note,
        "contraction_note": contraction["evidence_note"],
        "causal_boundary": (
            "机制边界由历史相对收益与捕获率描述；gate 仍只作用于 train 选中变体，"
            "其他变体仅作非 gate 披露。"
        ),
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
    r643b = json.loads(_paths()["r643b_result"].read_text(encoding="utf-8"))
    r644_payload = json.loads(_paths()["r644_result"].read_text(encoding="utf-8"))

    runs: dict[str, dict[str, Any]] = {}

    def register_run(
        variant: str, window: str, cost: str, score_field: str
    ) -> dict[str, Any]:
        start, end = c["windows"][window]
        label = f"r645_{variant}_{window}_{cost}"
        print(f"R645: running {label}", flush=True)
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
            raise RuntimeError(f"R645 manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R645 run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R645 run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = run["formal_evidence"]["run_id"]
        run["metrics"] = r644._r630()._run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    # === 1. Frozen 10 variants × four windows × cost ladder = 90 runs ===
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                register_run(
                    variant, window, cost, c["score_fields"][variant]
                )
    if len(runs) != 90:
        raise RuntimeError(f"R645 run count {len(runs)} != 90")

    relative: dict[str, Any] = {}
    for variant in c["variants"]:
        relative[variant] = _relative_metrics_for_variant(
            variant, runs, hs300, equal_weight
        )
    control_relative = r630["metrics"]["control_relative_metrics"]

    # === 2. Structural: strict-zero K=6/w_max=1 must match R644 B_K6 9/9 ===
    structural_variant = c["structural_b_k6_variant"]
    b_k6_vs_r644 = _compare_run_variant(
        label="b_k6_w1_vs_r644_published_b_k6",
        variant=structural_variant,
        actual_runs=runs,
        expected_variant=r644_payload["metrics"]["variants"][
            "conditional_state_ep_b_k6"
        ],
        actual_relative=relative[structural_variant],
        expected_relative=r644_payload["metrics"]["relative_metrics"][
            "conditional_state_ep_b_k6"
        ],
    )
    if not b_k6_vs_r644["pass"]:
        raise RuntimeError(
            "R645 K=6/w_max=1 vs R644 structural check failed: "
            f"{b_k6_vs_r644['mismatches']}"
        )
    print("R645: K=6/w_max=1 matches R644 B_K6 9/9 bit-for-bit", flush=True)

    exit_check = binding["score_diagnostics"][
        "b_k6_exit_period_vs_r630_conditional"
    ]
    if not exit_check["exact_float_equal"]:
        raise RuntimeError(
            f"R645 B_K6 n_active<6 vs R630 conditional mismatch: {exit_check}"
        )
    contraction_score_check = binding["score_diagnostics"][
        "contraction_control_score_equivalence"
    ]
    if not contraction_score_check[
        "exact_float_equal_wide_open_or_fallback"
    ]:
        raise RuntimeError(
            "R645 contraction control changed wide-open/fallback score: "
            f"{contraction_score_check}"
        )

    static_check = _static_control_crosscheck()
    if not static_check["pass"]:
        raise RuntimeError(
            f"R645 static control crosscheck failed: {static_check['mismatches']}"
        )

    variants = {
        variant: _variant_public(variant, runs) for variant in c["variants"]
    }

    # === 3. Train-only selection over all ten points and BH-FDR ===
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
        raise RuntimeError("R645 no primary variant selected")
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
                seed=64501,
            ),
            "validation_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|validation|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64502,
            ),
            "recent_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|recent|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64504,
            ),
        },
    }

    # === 6. Real generic selector diagnostic + standard parameter artifacts ===
    standard_parameter_mc_diagnostic = _standard_parameter_mc_diagnostic(
        points
    )
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r645_parameter_plots_") as raw_dir:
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
            prefix="r645_ep_injection_boundary_parameter",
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
            f"R645 standard validation failed: {checked['errors']}"
        )

    # === 7. Mechanism disclosures: heatmap, contraction, beta/alpha ===
    heat_rows = _heatmap_rows(relative, runs, control_relative)
    contraction = _contraction_comparison(
        relative,
        runs,
        binding["score_diagnostics"],
        hs300,
        control_relative,
    )
    mechanism_boundary = _mechanism_boundary(heat_rows, contraction)
    beta_alpha_all = {
        variant: _beta_alpha_validation(
            runs[f"{variant}|validation|2x"], hs300
        )
        for variant in c["variants"]
    }
    beta_alpha_comparison = {
        "window": "validation_2x",
        "method": "newey_west_hac_lag20_ols_daily_excess_on_hs300",
        "results": beta_alpha_all,
        "selected_variant": selected_variant,
        "strict_zero_k6": contraction["beta_alpha_validation_2x"][
            "strict_zero"
        ],
        "contraction_0p1_k6": contraction["beta_alpha_validation_2x"][
            "contraction_0p1"
        ],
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
            {
                "label": "R630 static13",
                **metric_record(control_relative),
            },
            {
                "label": "R630 conditional_equal",
                **metric_record(r630["metrics"]["relative_metrics"]),
            },
            {
                "label": "R643B A_wmax1",
                **metric_record(
                    r643b["metrics"]["relative_metrics"][
                        "conditional_state_ep_a_wmax1"
                    ]
                ),
            },
            {
                "label": "R644 B_K6",
                **metric_record(
                    r644_payload["metrics"]["relative_metrics"][
                        "conditional_state_ep_b_k6"
                    ]
                ),
            },
            {
                "label": f"R645 selected {selected_variant}",
                **metric_record(selected_relative),
            },
        ],
        "sources": {
            "r630_result_sha256": sha256(_paths()["r630_result"]),
            "r643b_result_sha256": sha256(_paths()["r643b_result"]),
            "r644_result_sha256": sha256(_paths()["r644_result"]),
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
        "K=6/w_max=1/contraction_w=0 9 runs matched R644 published B_K6 "
        f"bit-for-bit: {b_k6_vs_r644['pass']}"
    )
    negative.append(
        "K=6/w_max=1/contraction_w=0 n_active<6 matched R630 conditional "
        f"score: {exit_check['exact_float_equal']}"
    )
    negative.append(
        "contraction 0.1 matched strict zero outside contraction regime: "
        f"{contraction_score_check['exact_float_equal_wide_open_or_fallback']}"
    )
    negative.append(mechanism_boundary["w_max_effect_note"])
    negative.append(mechanism_boundary["contraction_note"])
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
            "b_k6_w1_vs_r644_published_b_k6": b_k6_vs_r644,
            "b_k6_n_active_lt6_vs_r630_conditional": exit_check,
            "contraction_control_score_equivalence": contraction_score_check,
            "static13_control_r630_vs_r636": static_check,
        },
        "score_diagnostics": binding["score_diagnostics"],
        "selection": selection,
        "bh_fdr": bh_fdr,
        "gate": gate,
        "mirror_gate": mirror_gate,
        "heatmap": {
            "grid_w_max": list(c["heatmap_w_max"]),
            "rows": heat_rows,
        },
        "contraction_comparison": contraction,
        "mechanism_boundary": mechanism_boundary,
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
        "research_id": "R645",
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
            "research_id": "R645",
            "research_type": RESEARCH_TYPE,
            "runner": "scripts/research_r645_ep_injection_boundary.py",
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
    metrics = payload["metrics"]
    c = _constants()
    selection = metrics["selection"]
    selected = selection["selected_variant"]
    gate = metrics["gate"]
    mirror = metrics["mirror_gate"]
    structural = metrics["structural_checks"]
    mechanism = metrics["mechanism_boundary"]
    contraction = metrics["contraction_comparison"]
    diag = metrics["score_diagnostics"]
    bh = metrics["bh_fdr"]
    lines = [
        "# R645 — EP 注入机制边界：阈值 K、宽开幅度与收缩期严格退出",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> Train 选中：`{selected}`。结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 固定池：{metrics['universe']['summary']['selected_count']} 只；`selected_symbols_sha256={metrics['universe']['selected_symbols_sha256']}`。",
        f"- **K=6/w_max=1/contraction_w=0 与 R644 B_K6 9/9 run 逐位一致**：`{structural['b_k6_w1_vs_r644_published_b_k6']['pass']}`（mismatches={structural['b_k6_w1_vs_r644_published_b_k6']['mismatches']}）。",
        f"- K=6 严格 0 在 n_active<6 的 score 与 R630 conditional_equal 一致：`{structural['b_k6_n_active_lt6_vs_r630_conditional']['exact_float_equal']}`（{structural['b_k6_n_active_lt6_vs_r630_conditional']['rows']} 行）。",
        f"- 收缩期 0.1 对照在宽开/fallback 区间与严格 0 一致：`{structural['contraction_control_score_equivalence']['exact_float_equal_wide_open_or_fallback']}`；收缩区实际改变 {structural['contraction_control_score_equivalence']['contraction_changed_rows_vs_zero']} / {structural['contraction_control_score_equivalence']['contraction_rows']} 行。",
        f"- R630 static13 control 9-run 与 R636 交叉核对：`{structural['static13_control_r630_vs_r636']['pass']}`。",
        f"- 选中变体 14 条 gate：通过 `{sum(1 for value in gate['checks'].values() if value)}` / 失败 `{sum(1 for value in gate['checks'].values() if not value)}`；结论 `{payload['research_gate_conclusion']}`。",
        f"- validation 2x 超额 `{_fmt_percent(metrics['relative_metrics'][selected]['validation_excess_hs300_annual'])}`；full 2x `{_fmt_percent(metrics['relative_metrics'][selected]['excess_hs300_annual'])}`；recent 2x `{_fmt_percent(metrics['relative_metrics'][selected]['excess_hs300_recent'])}`。",
        f"- w_max 幅度：{mechanism['w_max_effect_note']}",
        f"- 收缩期边界：{mechanism['contraction_note']}",
        f"- 三项机制基线同时成立的 K×w_max 单元格：`{mechanism['viable_cells_all_three_baselines']}`。",
        f"- 选中变体 BH-FDR：p=`{metrics['selected_bh_fdr']['p_value']:.10f}`，q=`{metrics['selected_bh_fdr']['q_value']:.10f}`，q<=0.20=`{metrics['selected_bh_fdr']['q_le_0_20']}`。",
        "",
        "## 结构校验与冻结边界",
        "",
        "| check | pass | rows/runs | mismatches |",
        "| --- | --- | ---: | --- |",
        f"| K=6/w=1 vs R644 B_K6（9 run 逐位） | {structural['b_k6_w1_vs_r644_published_b_k6']['pass']} | {structural['b_k6_w1_vs_r644_published_b_k6']['compared_run_count']} | {structural['b_k6_w1_vs_r644_published_b_k6']['mismatches']} |",
        f"| K=6 严格 0 的 n_active<6 vs R630 conditional_equal | {structural['b_k6_n_active_lt6_vs_r630_conditional']['exact_float_equal']} | {structural['b_k6_n_active_lt6_vs_r630_conditional']['rows']} | {structural['b_k6_n_active_lt6_vs_r630_conditional']['null_mismatch_rows']} null |",
        f"| 收缩 0.1 vs 严格 0（宽开/fallback） | {structural['contraction_control_score_equivalence']['exact_float_equal_wide_open_or_fallback']} | {structural['contraction_control_score_equivalence']['wide_open_and_fallback_rows']} | {structural['contraction_control_score_equivalence']['max_abs_difference_wide_open_or_fallback']} |",
        f"| R630 static vs R636 static13_control | {structural['static13_control_r630_vs_r636']['pass']} | {structural['static13_control_r630_vs_r636']['compared_run_count']} | {structural['static13_control_r630_vs_r636']['mismatches']} |",
        "",
        f"- 73-pair hash：`{diag['confirmed_pairs_sha256']}`。",
        f"- EP custom file：`{c['ep_custom_file_sha256']}`；definition fingerprint：`{c['ep_definition_fingerprint']}`。",
        f"- 冻结 run 数：`{metrics['run_count']}`；run matrix：`{len(metrics['run_matrix'])}`。",
        "",
        "## Train-only 选参与 BH-FDR（10 点 family）",
        "",
        "选择规则：train 2x excess Sharpe 降序；并列取 train annual excess HS300 高者；仍并列取冻结 grid order 小者。validation/recent/full/BH 均不参与选择。",
        "",
        "| order | variant | K | w_max | contraction_w | train excess Sharpe | train annual excess | validation excess | full excess | recent excess | NW p | BH q | q<=0.20 |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    point_by_variant = {point["parameter"]: point for point in selection["points"]}
    for order, variant in enumerate(c["variants"]):
        point = point_by_variant[variant]
        params = c["weight_params"][variant]
        lines.append(
            f"| {order} | {variant} | {params['K']} | {params['w_max']} | {params['contraction_w']} | "
            f"{_fmt_num(point['train_excess_sharpe'])} | {_fmt_percent(point['train_annual_excess_hs300'])} | "
            f"{_fmt_percent(point['validation_excess_hs300_annual'])} | {_fmt_percent(point['full_excess_hs300_annual'])} | "
            f"{_fmt_percent(point['recent_excess_hs300'])} | {point['p_value']:.10f} | {point['q_value']:.10f} | "
            f"{point['bh_significant_q_le_0_20']} |"
        )
    lines += [
        "",
        f"- BH family size=`{bh['family_size']}`，baseline=`{bh['baseline']}`，NW lag=`{bh['newey_west_lag']}`。",
        f"- BH 显著点（q<=0.20）：`{bh['q_le_0_20']}`；BH 不参与选参、不放宽 gate。",
        "",
        "## 选中变体 14 gate",
        "",
        "| # | gate | 判定 | 数值 | 差距 |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for index, row in enumerate(gate["table"], start=1):
        verdict = "PASS" if row["pass"] else "**FAIL**"
        lines.append(
            f"| {index} | {row['check']} | {verdict} | {row['display']} | {row['gap']} |"
        )
    lines += [
        "",
        f"- stress 3x full 年化超额：`{_fmt_percent(gate['stress_3x_excess_annual'])}`；全部 full run 最大平均敞口：`{gate['max_avg_exposure_all_full_runs']:.4f}`。",
        f"- mirror gate（static13_control 为 primary、selected 为 control）：pass=`{mirror['pass']}`，failed=`{mirror['failed']}`；仅披露，不改变 primary gate。",
        "",
        "## K×w_max 热力表（非 gate 机制披露）",
        "",
        "### Validation 2x excess HS300",
        "",
        "| K \\ w_max | 0.5 | 1.0 | 1.5 |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for k in (5, 6, 7):
        row_by_w = {
            float(row["w_max"]): row
            for row in metrics["heatmap"]["rows"]
            if int(row["K"]) == k
        }
        lines.append(
            f"| {k} | {_fmt_percent(row_by_w[0.5]['validation_excess_hs300_annual'])} | "
            f"{_fmt_percent(row_by_w[1.0]['validation_excess_hs300_annual'])} | "
            f"{_fmt_percent(row_by_w[1.5]['validation_excess_hs300_annual'])} |"
        )
    lines += [
        "",
        "### Full 2x excess HS300",
        "",
        "| K \\ w_max | 0.5 | 1.0 | 1.5 |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for k in (5, 6, 7):
        row_by_w = {
            float(row["w_max"]): row
            for row in metrics["heatmap"]["rows"]
            if int(row["K"]) == k
        }
        lines.append(
            f"| {k} | {_fmt_percent(row_by_w[0.5]['full_excess_hs300_annual'])} | "
            f"{_fmt_percent(row_by_w[1.0]['full_excess_hs300_annual'])} | "
            f"{_fmt_percent(row_by_w[1.5]['full_excess_hs300_annual'])} |"
        )
    lines += [
        "",
        "### Recent 2x excess HS300",
        "",
        "| K \\ w_max | 0.5 | 1.0 | 1.5 |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for k in (5, 6, 7):
        row_by_w = {
            float(row["w_max"]): row
            for row in metrics["heatmap"]["rows"]
            if int(row["K"]) == k
        }
        lines.append(
            f"| {k} | {_fmt_percent(row_by_w[0.5]['recent_excess_hs300'])} | "
            f"{_fmt_percent(row_by_w[1.0]['recent_excess_hs300'])} | "
            f"{_fmt_percent(row_by_w[1.5]['recent_excess_hs300'])} |"
        )
    lines += [
        "",
        "### 三项机制基线（validation>=-2% 且 full/recent 同时超 static13）",
        "",
        "| K | w_max | validation>=-2% | full>static | recent>static | 三项同时 |",
        "| ---: | ---: | --- | --- | --- | --- |",
    ]
    for row in metrics["heatmap"]["rows"]:
        lines.append(
            f"| {row['K']} | {row['w_max']} | {row['validation_meets_minus_2pct']} | "
            f"{row['full_beats_static']} | {row['recent_beats_static']} | {row['all_three_viable']} |"
        )
    lines += [
        "",
        f"- K 边界披露：{mechanism['causal_boundary']}",
        f"- w_max 幅度披露：{mechanism['w_max_effect_note']}",
        "",
        "## 收缩期严格 0 vs 收缩期 0.1",
        "",
        f"- 严格 0：`{contraction['strict_zero_variant']}`；收缩 0.1：`{contraction['contraction_0p1_variant']}`。",
        f"- 2x 差（0.1 minus 0）：validation=`{_fmt_percent(contraction['validation_2x_delta_contraction_minus_strict'])}`，full=`{_fmt_percent(contraction['full_2x_delta_contraction_minus_strict'])}`，recent=`{_fmt_percent(contraction['recent_2x_delta_contraction_minus_strict'])}`。",
        f"- {contraction['evidence_note']}",
        "",
        "| window | cost | strict 0 total return | 0.1 total return | strict 0 annual excess | 0.1 annual excess | delta |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in contraction["rows"]:
        lines.append(
            f"| {row['window']} | {row['cost']} | {_fmt_percent(row['strict_zero']['total_return'])} | "
            f"{_fmt_percent(row['contraction_0p1']['total_return'])} | "
            f"{_fmt_percent(row['strict_zero']['excess_hs300_annual'])} | "
            f"{_fmt_percent(row['contraction_0p1']['excess_hs300_annual'])} | "
            f"{_fmt_percent(row['delta_excess_hs300_annual'])} |"
        )
    lines += [
        "",
        "## 10 变体 × 窗口 × 成本表（90 run）",
        "",
        "| variant | window | cost | total return | annual return | Sharpe | max drawdown | excess HS300 annual | excess HS300 recent | validation excess | excess Sharpe | downside capture | upside capture |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                row = metrics["variants"][variant][window][cost]
                stats, m = _row_stats(row)
                lines.append(
                    f"| {variant} | {window} | {cost} | {_fmt_percent(stats.get('total_return'))} | "
                    f"{_fmt_percent(stats.get('annual_return'))} | {_fmt_num(stats.get('sharpe'))} | "
                    f"{_fmt_percent(stats.get('max_drawdown'))} | {_fmt_percent(m.get('excess_hs300_annual'))} | "
                    f"{_fmt_percent(m.get('excess_hs300_recent'))} | "
                    f"{_fmt_percent(m.get('validation_excess_hs300_annual'))} | "
                    f"{_fmt_num(m.get('excess_sharpe'))} | {_fmt_num(m.get('downside_capture'))} | "
                    f"{_fmt_num(m.get('upside_capture'))} |"
                )
    lines += [
        "",
        "## 每变体 validation beta_excess / alpha_cum（NW20）与 EP 开启占比",
        "",
        "| variant | K | w_max | contraction | beta_excess | alpha_cum | NW20 t(beta) | validation EP active share | full EP active share | recent EP active share |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        params = c["weight_params"][variant]
        item = metrics["beta_alpha_comparison"]["results"][variant]
        active_validation = diag["ep_active_share_by_window"]["validation"][
            variant
        ]
        active_full = diag["ep_active_share_by_window"]["full"][variant]
        active_recent = diag["ep_active_share_by_window"]["recent"][variant]
        if item.get("status") == "ok":
            beta_value = _fmt_num(item["beta"]["beta"])
            alpha_value = _fmt_percent(item["alpha_cum"])
            beta_t = _fmt_num(item["beta"]["beta_newey_west_t"])
        else:
            beta_value = "null"
            alpha_value = item.get("status")
            beta_t = "null"
        lines.append(
            f"| {variant} | {params['K']} | {params['w_max']} | {params['contraction_w']} | "
            f"{beta_value} | {alpha_value} | {beta_t} | {_fmt_percent(active_validation)} | "
            f"{_fmt_percent(active_full)} | {_fmt_percent(active_recent)} |"
        )
    lines += [
        "",
        "### 阈值 K 的门控开启占比（EP rank 有效日）",
        "",
        "| K | full | train | validation | recent |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for k in (5, 6, 7):
        item = diag["threshold_open_share_by_k"][str(k)]
        lines.append(
            f"| {k} | {_fmt_percent(item['full']['wide_open_ep_effective_share'])} | "
            f"{_fmt_percent(item['train']['wide_open_ep_effective_share'])} | "
            f"{_fmt_percent(item['validation']['wide_open_ep_effective_share'])} | "
            f"{_fmt_percent(item['recent']['wide_open_ep_effective_share'])} |"
        )
    lines += [
        "",
        "- fallback 频率：" + "; ".join(
            f"{window}={item['fallback_rows']}/{item['rows']} ({item['fallback_share']:.2%})"
            for window, item in diag["fallback_by_window"].items()
        ) + "。",
        "",
        "## 已发布历史对照（validation / full / recent）",
        "",
        "| row | full excess | validation excess | recent excess | gap to -2% | excess Sharpe | downside | upside |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["published_comparison"]["rows"]:
        lines.append(
            f"| {row['label']} | {_fmt_percent(row['full_excess_hs300_annual'])} | "
            f"{_fmt_percent(row['validation_excess_hs300_annual'])} | "
            f"{_fmt_percent(row['recent_excess_hs300'])} | "
            f"{_fmt_percent(row['validation_gap_to_noise_floor'])} | "
            f"{_fmt_num(row['excess_sharpe'])} | {_fmt_num(row['downside_capture'])} | "
            f"{_fmt_num(row['upside_capture'])} |"
        )
    lines += [
        "",
        "## 标准验证",
        "",
        f"- GBM：status=`{metrics['standard_validation']['gbm']['status']}`，required=`{metrics['standard_validation']['gbm']['required']}`；理由：{metrics['standard_validation']['gbm']['reason']}",
        f"- parameter MC：status=`{metrics['standard_validation']['parameter_mc']['status']}`，grid_size=`{metrics['standard_validation']['parameter_mc']['grid_size']}`，selection_policy=`{metrics['standard_validation']['parameter_mc']['selection_policy']}`。",
        f"- 真调 `select_standard_parameter` 的 diagnostic selected：`{metrics['standard_parameter_mc_diagnostic']['selected']}`。",
        f"- bootstrap：moving block，block_size=`{c['bootstrap_block']}`，paths=`{c['bootstrap_paths']}`。",
        f"- 参数图 artifacts：`{metrics['standard_validation']['artifacts']}`。",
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
        "research_id": "R645",
        "round": "R645",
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
        raise FileExistsError("R645 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R645 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R645",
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
