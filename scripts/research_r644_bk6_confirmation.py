#!/usr/bin/env python3
"""R644: B_K6 单候选预注册确认 + K 阈值稳健性。

纯历史 diagnostic_simulation。R643B 在固定 283 只当前成分池上发现
conditional_state_ep_b_k6（R578 73-pair 门控 + EP 因子按 n_active>=6 阈值
开关：活跃核心因子>=6 时 EP 权重 1，否则 0，fallback 期恒 0）validation
2x 超额首次转正（+0.27%），但 R643B 冻结的 train-only excess Sharpe 选参
选中了 A_wmax1，B_K6 未被选中。本轮是全新预注册的确认研究：把 B_K6 作为
唯一 primary 候选（不再做网格选参），检验它能否独立通过 14 gate，并检验
K 阈值稳健性（K∈{5,6,7}）。

评分定义（与 R643B B_K6 完全一致）：
- 13 个核心因子按 R578 73-pair 门控逐因子二元选择；support>=0.5 进入权重 1，
  活跃核心因子数 n_active <2 时 fallback 为全部 13 核心因子权重 1。
- uf_ep_roe_pb（R635 冻结，方向 high）的权重 w_t：n_active >= K 时 w_t=1，
  否则 w_t=0，K ∈ {5,6,7}；fallback 期（n_active<2）w_t=0。
- active 期 composite = (Σ_active core_rank + w_t × ep_rank) / (n_active + w_t)；
  fallback 期 composite = (Σ_13 core_rank + w_t × ep_rank) / (13 + w_t)，
  其中 fallback 期 w_t=0，即纯 13 核心（与 R630 conditional_equal 一致）。
- EP rank 为 null 时从分子与分母同时跳过（与 R636/R638/R643B 一致）。

结构校验：
- B_K6 的 9 run 必须与 R643B 已发布 B_K6 数字逐位一致。
- B_K6 在 n_active<6 的日子 score 必须与 R630 conditional_equal 一致
  （EP 退出期 = 纯门控）。
- static13_control 采用 R630 static_equal 已发布 9 run，与 R636 交叉核对。

3 变体（K∈{5,6,7}）× 9 run = 27 run。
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
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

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
from app.research.gate_policy_excess import evaluate_gate_policy_excess  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r644_bk6_confirmation_preregistration.json"
)


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r644_bk6_confirmation_result.json",
        "markdown": research / "r644_bk6_confirmation_result.md",
        "attempt": research / "r644_attempt1_failure.json",
        "r643b_prereg": research / "r643b_state_conditioned_ep_weight_preregistration.json",
        "r643b_result": research / "r643b_state_conditioned_ep_weight_result.json",
        "r643b_markdown": research / "r643b_state_conditioned_ep_weight_result.md",
        "r643b_runner": ROOT / "scripts" / "research_r643b_state_conditioned_ep_weight.py",
        "kline": ROOT / "data" / "kline_daily_enriched",
        "v3": ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r635_prereg": research / "r635_core_extension_portfolio_preregistration.json",
        "r635_result": research / "r635_core_extension_portfolio_result.json",
        "r635_markdown": research / "r635_core_extension_portfolio_result.md",
        "r635_runner": ROOT / "scripts" / "research_r635_core_extension_portfolio.py",
        "r636_prereg": research / "r636_conditional_extension_interaction_preregistration.json",
        "r636_result": research / "r636_conditional_extension_interaction_result.json",
        "r636_markdown": research / "r636_conditional_extension_interaction_result.md",
        "r636_runner": ROOT / "scripts" / "research_r636_conditional_extension_interaction.py",
        "r638_prereg": research / "r638_gated_extension_weight_grid_preregistration.json",
        "r638_result": research / "r638_gated_extension_weight_grid_result.json",
        "r638_markdown": research / "r638_gated_extension_weight_grid_result.md",
        "r638_runner": ROOT / "scripts" / "research_r638_gated_extension_weight_grid.py",
        "r601_runner": ROOT / "scripts" / "research_r601_r578_parameter_grid.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


def _constants() -> dict[str, Any]:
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
        "primary_variant": "conditional_state_ep_b_k6",
        "robustness_variants": (
            "conditional_state_ep_b_k5",
            "conditional_state_ep_b_k6",
            "conditional_state_ep_b_k7",
        ),
        "variants": (
            "conditional_state_ep_b_k5",
            "conditional_state_ep_b_k6",
            "conditional_state_ep_b_k7",
        ),
        "score_fields": {
            "conditional_state_ep_b_k5": "r644_state_ep_b_k5_score",
            "conditional_state_ep_b_k6": "r644_state_ep_b_k6_score",
            "conditional_state_ep_b_k7": "r644_state_ep_b_k7_score",
        },
        "weight_params": {
            "conditional_state_ep_b_k5": {"scheme": "B", "w_max": 1.0, "K": 5},
            "conditional_state_ep_b_k6": {"scheme": "B", "w_max": 1.0, "K": 6},
            "conditional_state_ep_b_k7": {"scheme": "B", "w_max": 1.0, "K": 7},
        },
        "min_active_factors": 2,
        "support_threshold": 0.5,
        "ep_factor_id": "uf_ep_roe_pb",
        "ep_custom_file_sha256": "bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19",
        "ep_definition_fingerprint": "sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e",
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
    }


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
def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


@lru_cache(maxsize=None)
def _r632b() -> Any:
    return _load_module("research_r632b_untested_factor_screen")


@lru_cache(maxsize=None)
def _r635() -> Any:
    return _load_module("research_r635_core_extension_portfolio")


@lru_cache(maxsize=None)
def _r636() -> Any:
    return _load_module("research_r636_conditional_extension_interaction")


@lru_cache(maxsize=None)
def _r638() -> Any:
    return _load_module("research_r638_gated_extension_weight_grid")


@lru_cache(maxsize=None)
def _r578() -> Any:
    return _r630().R578


@lru_cache(maxsize=None)
def _r554() -> Any:
    return _r630().R554


@lru_cache(maxsize=None)
def _r576() -> Any:
    return _load_module("research_r576_macro_conditional_ic")


@lru_cache(maxsize=None)
def _r601() -> Any:
    return _load_module("research_r601_r578_parameter_grid")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(raw).hexdigest()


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


def _gate_definitions() -> dict[str, Any]:
    """R578/R630 的 15 个 gate 字段（14 条 admission check），原样冻结。"""
    return dict(_r630().GATE_DEFINITIONS)


def _stress_gate_key(gates: dict[str, Any]) -> str:
    known = {
        "downside_capture_max",
        "excess_sharpe_min",
        "formal_evidence_required",
        "full_beats_static_control",
        "full_excess_annual_min",
        "max_exposure_pct",
        "no_leverage",
        "primary_core_excess",
        "primary_symmetric_capture_diagnostic",
        "recent_beats_static_control",
        "recent_excess_annual_positive",
        "upside_capture_min_defensive",
        "validation_beats_static_control",
        "validation_excess_noise_floor",
    }
    candidates = [key for key in gates if key not in known]
    if len(candidates) != 1:
        raise RuntimeError(f"cannot resolve stress gate key from {sorted(gates)}")
    return candidates[0]


def _gate_table_specs(control_label: str, gates: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    stress_key = _stress_gate_key(gates)
    return (
        {"check": "downside_capture_max", "prereg_keys": ["downside_capture_max"], "kind": "relative", "metric": "downside_capture", "threshold": 1.0, "operator": "<"},
        {"check": "excess_sharpe_min", "prereg_keys": ["excess_sharpe_min"], "kind": "relative", "metric": "excess_sharpe", "threshold": 0.4, "operator": ">="},
        {"check": "formal_evidence_all_passed", "prereg_keys": ["formal_evidence_required"], "kind": "boolean", "threshold": True, "operator": "=="},
        {"check": f"full_beats_{control_label}_control", "prereg_keys": [f"full_beats_{control_label}_control"], "kind": "comparator", "window": "full", "threshold": 0.0, "operator": "spread>"},
        {"check": "full_excess_annual_min", "prereg_keys": ["full_excess_annual_min"], "kind": "relative", "metric": "excess_hs300_annual", "threshold": 0.08, "operator": ">="},
        {"check": "no_leverage_max_exposure", "prereg_keys": ["max_exposure_pct", "no_leverage"], "kind": "exposure", "threshold": 1.0, "operator": "<="},
        {"check": "primary_core_excess", "prereg_keys": ["primary_core_excess"], "kind": "boolean", "threshold": True, "operator": "=="},
        {"check": "primary_symmetric_capture_diagnostic", "prereg_keys": ["primary_symmetric_capture_diagnostic"], "kind": "boolean", "threshold": True, "operator": "=="},
        {"check": f"recent_beats_{control_label}_control", "prereg_keys": [f"recent_beats_{control_label}_control"], "kind": "comparator", "window": "recent", "threshold": 0.0, "operator": "spread>"},
        {"check": "recent_excess_annual_positive", "prereg_keys": ["recent_excess_annual_positive"], "kind": "relative", "metric": "excess_hs300_recent", "threshold": 0.0, "operator": ">"},
        {"check": stress_key, "prereg_keys": [stress_key], "kind": "stress", "threshold": gates[stress_key], "operator": ">="},
        {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
        {"check": f"validation_beats_{control_label}_control", "prereg_keys": [f"validation_beats_{control_label}_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
        {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
    )


def _candidate_binding() -> dict[str, Any]:
    """绑定 uf_ep_roe_pb 的 R635/R632B 冻结定义。"""
    c = _constants()
    r635_binding = _r635()._candidate_binding()
    ep = r635_binding["factors"].get(c["ep_factor_id"])
    if ep is None:
        raise RuntimeError("R635 candidate binding missing uf_ep_roe_pb")
    if ep["custom_file_sha256"] != c["ep_custom_file_sha256"]:
        raise RuntimeError("uf_ep_roe_pb custom file changed")
    if ep["definition_fingerprint"] != c["ep_definition_fingerprint"]:
        raise RuntimeError("uf_ep_roe_pb definition fingerprint changed")
    if int(ep["frozen_orientation_sign"]) != 1 or ep["evaluation_direction"] != "high":
        raise RuntimeError("uf_ep_roe_pb orientation changed")
    return {
        "r632b_factor_definition_bundle_sha256": r635_binding["factor_definition_bundle_sha256"],
        "factors": {"uf_ep_roe_pb": ep},
    }


def _score_binding_for_prepared(prepared: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field in fields:
        if field not in prepared.market_data.fields:
            raise RuntimeError(f"prepared matrix missing score field: {field}")
        out[field] = _r630().array_digest(prepared.market_data.fields[field])
    return out


def _weight_expr_for_variant(variant: str, fallback: pl.Expr, n_active_f: pl.Expr) -> pl.Expr:
    """按变体构造 w_t = f(n_active) 的 polars 表达式。

    fallback 期（n_active<2）所有方案 w_t=0（EP 完全退出，纯 13 核心）。
    """
    c = _constants()
    params = c["weight_params"][variant]
    scheme = params["scheme"]
    if scheme == "A":
        w_max = float(params["w_max"])
        if w_max == 0.0:
            return pl.lit(0.0)
        return pl.when(fallback).then(0.0).otherwise(w_max * n_active_f / 13.0)
    if scheme == "B":
        w_max = float(params["w_max"])
        k = float(params["K"])
        return pl.when(fallback).then(0.0).otherwise(
            pl.when(n_active_f >= k).then(w_max).otherwise(0.0)
        )
    raise RuntimeError(f"unknown weight scheme: {scheme}")


def _conditional_panel(
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
    universe: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """构造 13 核心 rank 与 5 个 n_active 条件化 EP score。

    R578 的真实 conditional 语义（不是对 core_score 做标量乘数）：
    每个核心因子按确认 pair 的宏观状态多数投票得到 support；
    support>=0.5 的核心因子进入等权 composite；活跃核心因子数 <2 时
    fallback 为全部 13 核心因子权重 1。新因子 EP 没有 pair，不参与投票，
    其权重 w_t = f(n_active) 随门控活跃状态缩放；fallback 期 w_t=0，
    即 EP 完全退出，composite 退化为纯 13 核心（= R630 conditional_equal）。
    """
    c = _constants()
    r578 = _r578()
    rank_frame, core_diag = _r635()._core_rank_frame(panel, candidate_panel)
    expected = panel.select("symbol", "date").sort(["date", "symbol"])
    if not rank_frame.select("symbol", "date").sort(["date", "symbol"]).equals(expected):
        raise RuntimeError("core rank frame symbol/date axis mismatch")

    # EP：与 R635/R636/R638 完全相同的 R632B work panel 物化路径。
    r632 = _r632b()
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
        _r635()
        ._directional_percentile_expr(c["ep_factor_id"], "high")
        .cast(pl.Float64)
        .alias("_r644_rank_ep")
    )

    # R578 宏观状态与逐因子 support：原样复用 state_frame 与 pair 表。
    pairs = r578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    macro_frame = r578._load_macro_frame(ROOT)
    state_frames = []
    for macro_id in sorted({str(row["macro_id"]) for row in pairs}):
        state = _r576().state_frame(
            macro_frame,
            macro_id,
            start=c["start"],
            train_end=c["train_end"],
        )
        state_frames.append(state.select("date", pl.col("_high").alias(f"_state_{macro_id}")))
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    rank_frame = rank_frame.join(states, on="date", how="left").sort(["date", "symbol"])

    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    pair_by_factor: dict[str, list[dict[str, Any]]] = {factor_id: [] for factor_id in factor_ids}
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
        support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
            len(factor_pairs)
        )
        rank_frame = rank_frame.with_columns(
            support.alias(f"_support_{factor_id}"),
            (support >= c["support_threshold"]).cast(pl.Int8).alias(f"_active_{factor_id}"),
        )

    rank_frame = rank_frame.with_columns(
        pl.sum_horizontal([pl.col(f"_active_{factor_id}") for factor_id in factor_ids]).alias(
            "_n_active"
        )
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
        (numerator / denominator * 100.0).alias("_r644_r578_score_recomputed")
    )

    comparison = (
        rank_frame.select("symbol", "date", "_r644_r578_score_recomputed")
        .join(
            panel.select("symbol", "date", "score"),
            on=["symbol", "date"],
            how="full",
            coalesce=True,
        )
    )
    score_null_mismatch = comparison.filter(
        pl.col("_r644_r578_score_recomputed").is_null() != pl.col("score").is_null()
    ).height
    score_max_abs_diff = float(
        comparison.select(
            (pl.col("_r644_r578_score_recomputed") - pl.col("score")).abs().max()
        ).item()
        or 0.0
    )
    if score_null_mismatch or score_max_abs_diff > 1e-9:
        raise RuntimeError(
            "R578 conditional score reconstruction mismatch: "
            f"null={score_null_mismatch}, max_abs={score_max_abs_diff}"
        )

    # EP 权重表达式：EP 为 null 时分子和分母同时跳过（与 R636/R638 一致）。
    ep_not_null = pl.col("_r644_rank_ep").is_not_null()
    weighted_ep_numerator = pl.when(ep_not_null).then(pl.col("_r644_rank_ep")).otherwise(0.0)
    weighted_ep_denominator = pl.when(ep_not_null).then(1.0).otherwise(0.0)

    n_active_f = pl.col("_n_active").cast(pl.Float64)

    # 每个变体的 w_t 表达式与 score 字段。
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

    # B_K6 在 n_active<6 的日子 w_t=0，score 必须与 R630 conditional score
    # 逐位一致（EP 退出期 = 纯门控，与 R630 conditional_equal 一致）。
    b_k6_variant = c["primary_variant"]
    b_k6_field = field_by_variant[b_k6_variant]
    exit_rows = rank_frame.filter(pl.col("_n_active") < 6)
    exit_comparison = exit_rows.select("symbol", "date", b_k6_field).join(
        panel.select("symbol", "date", "score"),
        on=["symbol", "date"],
        how="inner",
    )
    if exit_comparison.height != exit_rows.height:
        raise RuntimeError(
            f"R644 B_K6 exit-period join row count {exit_comparison.height} != {exit_rows.height}"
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
            "R644 B_K6 n_active<6 score reconstruction mismatch: "
            f"null={exit_null_mismatch}, max_abs={exit_max_abs_diff}"
        )

    out = rank_frame.select(
        "symbol",
        "date",
        "_n_active",
        fallback.alias("_fallback"),
        *[field_by_variant[variant] for variant in c["variants"]],
    ).join(
        panel.select("symbol", "date", "score", "core_score", "active_factor_count"),
        on=["symbol", "date"],
        how="left",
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
            "non_null_ratio": round(non_null / full.height, 10) if full.height else None,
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

    # validation 期 n_active 分布与 EP 平均权重（额外披露）。
    val_start, val_end = c["windows"]["validation"]
    val_rows = out.filter((pl.col("date") >= val_start) & (pl.col("date") <= val_end))
    validation_active_distribution = (
        val_rows.group_by("_n_active").len().sort("_n_active").to_dicts()
    )
    ep_mean_weight_by_window: dict[str, Any] = {}
    for window, (start, end) in c["windows"].items():
        wrows = rank_frame.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        ep_mean_weight_by_window[window] = {
            variant: round(float(wrows[f"_w_t_{variant}"].mean()), 10)
            for variant in c["variants"]
        }

    core_sum_all = pl.sum_horizontal(
        [
            pl.when(pl.col(column).is_not_null()).then(pl.col(column)).otherwise(0.0)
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
        # fallback 期 w_t=0，composite 应等于纯 13 核心公式。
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
        "active_factor_distribution": active_distribution,
        "validation_active_distribution": validation_active_distribution,
        "ep_mean_weight_by_window": ep_mean_weight_by_window,
        "fallback_by_window": fallback_by_window,
        "fallback_equivalence": fallback_equivalence,
        "weight_score_coverage": {
            variant: coverage(field_by_variant[variant]) for variant in c["variants"]
        },
        "extra_factor_rank_coverage": {
            "ep": {
                "full_rows": int(out.height),
                "non_null_rows": int(rank_frame["_r644_rank_ep"].is_not_null().sum()),
            }
        },
        "r632b_work_panel_evidence": work_evidence,
        "gate_semantics": {
            "pair_table": "R577A/R578 73 confirmed pairs frozen; not retrained",
            "support": "sum(binary pair votes with null macro state=0) / n_pairs_of_factor",
            "support_threshold": c["support_threshold"],
            "min_active_factors": c["min_active_factors"],
            "fallback": "all 13 core factors weight 1; EP weight w_t=0 (EP fully exits)",
            "new_factors": "EP has no pair; does not vote; weight w_t=f(n_active) when rank non-null",
            "active_conditional": "(sum of active core factor ranks + w_t * EP rank) / (n_active + w_t)",
            "weight_functions": {
                "B_K5": "w_t = 1 if n_active>=5 else 0; fallback w_t=0",
                "B_K6": "w_t = 1 if n_active>=6 else 0; fallback w_t=0",
                "B_K7": "w_t = 1 if n_active>=7 else 0; fallback w_t=0",
            },
            "primary": "B_K6 (K=6, w_max=1) fixed; K=5/7 robustness disclosure only",
            "null_ep_semantics": "EP rank null skipped from both numerator and denominator",
        },
    }
    return out, diagnostics


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    return _r630()._prepared_preview(prepared)


def _load_fixed_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    base = _r630()._load_fixed_panel_and_prepared(Path(root))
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
    for window, _ in c["windows"].items():
        base_prepared = base["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(
            base_prepared,
            panel,
            list(extra_fields),
        )
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R644 prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(
                f"R644 prepared {window} dates {preview['dates']} != "
                f"{c['expected_prepared_dates'][window]}"
            )
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R644 prepared {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": _r630().array_digest(base_prepared.market_data.fields["score"]),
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
        "r635": (p["r635_prereg"], p["r635_result"], p["r635_markdown"], p["r635_runner"]),
        "r636": (p["r636_prereg"], p["r636_result"], p["r636_markdown"], p["r636_runner"]),
        "r638": (p["r638_prereg"], p["r638_result"], p["r638_markdown"], p["r638_runner"]),
        "r643b": (p["r643b_prereg"], p["r643b_result"], p["r643b_markdown"], p["r643b_runner"]),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in items.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    return out


def _snapshot_binding(root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    return _r630()._snapshot_binding(Path(root), universe, prepared_matrix)


def _runtime_binding() -> dict[str, Any]:
    return _r636()._runtime_binding()


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    prepared_matrix: dict[str, Any],
    source_binding: dict[str, Any],
    universe: dict[str, Any],
    candidate_binding: dict[str, Any],
) -> dict[str, str]:
    out: dict[str, str] = {
        "kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"],
        "kline_daily_enriched_through_2026_11_05": snapshot[
            "kline_daily_enriched_through_2026_11_05"
        ]["sha256"],
        "v3_timeseries": snapshot["v3_timeseries"]["sha256"],
        "membership": snapshot["membership_sha256"],
        "industry": snapshot["industry_sha256"],
        "confirmed_pairs": snapshot["confirmed_pairs_sha256"],
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "current_members": universe["current_members"]["sha256"],
        "fixed_pool_symbols": universe["selected_symbols_sha256"],
        "fixed_pool_coverage_table": universe["coverage_table_sha256"],
        "fixed_pool_exclusion_table": universe["exclusion_table_sha256"],
        "r632b_factor_definitions": candidate_binding["r632b_factor_definition_bundle_sha256"],
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        out[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for window, item in prepared_matrix.items():
        out[f"prepared_matrix_{window}_symbols"] = item["symbols_sha256"]
        out[f"prepared_matrix_{window}_dates"] = item["dates_sha256"]
        out[f"prepared_matrix_{window}_close"] = item["close_sha256"]
    for file_name, value in runtime_binding["files"].items():
        safe = file_name.replace("/", "_").replace(".", "_")
        out[f"runtime_{safe}"] = value
    for source, item in source_binding.items():
        for key, value in item.items():
            out[f"{source}_{key}"] = value
    for factor_id, item in candidate_binding["factors"].items():
        out[f"candidate_{factor_id}_definition_fingerprint"] = item["definition_fingerprint"]
        if item.get("custom_file_sha256"):
            out[f"candidate_{factor_id}_definition_file_sha256"] = item["custom_file_sha256"]
    return out


def _run_matrix_document() -> list[dict[str, Any]]:
    c = _constants()
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                rows.append(
                    {
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                    }
                )
    if len(rows) != 27:
        raise RuntimeError("R644 run matrix count mismatch")
    return rows


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R644",
        "research_type": RESEARCH_TYPE,
        "question": (
            "R643B 在固定 283 只当前成分池上发现 conditional_state_ep_b_k6（R578 73-pair "
            "门控 + EP 因子 n_active>=6 阈值开关）validation 2x 超额 +0.27%、full +16.38%、"
            "recent +9.31%、train +28.93%，但因 train-only excess Sharpe 选参未选中。"
            "本轮把 B_K6 作为唯一预注册 primary 候选，它能否独立通过 R578/R630 全部 14 条 "
            "admission gate？K∈{5,6,7} 阈值稳健性如何？"
        ),
        "hypothesis": (
            "B_K6 是 R643B 网格中唯一在 validation 转正且 full/recent 均超 static13 的候选；"
            "若其 14 gate 全过且 K=5/7 也满足 validation 底线与 full/recent 相对优势，则机制"
            "对 K 阈值稳健；若仅 K=6 通过，则如实报告阈值敏感。本候选在 R643B 4 点 family 中 "
            "BH q=0.247 > 0.20，统计显著未达标，只能作为 gate-passing 的统计边际候选。"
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
        "weight_params": {variant: params for variant, params in c["weight_params"].items()},
        "primary_variant": c["primary_variant"],
        "robustness_variants": list(c["robustness_variants"]),
        "control_variant_label": "R630 static_equal（static13_control）",
        "selection_protocol": {
            "selection_policy": "single_candidate_preregistered_confirmation",
            "primary_fixed": c["primary_variant"],
            "train_used_for_selection": False,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "k_robustness_used_for_selection": False,
            "k_robustness_gated": False,
            "k_robustness_note": "K∈{5,6,7} 仅作稳健性披露，不参与选参、不参与 gate。",
        },
        "statistics": {
            "newey_west_lag": c["nw_lag"],
            "bh_fdr_disclosure": "B_K6 在 R643B 4 点 family 中 p=0.1475528358、q=0.2474236536（Baseline=A_wmax0；NW lag20 单侧）；本轮单候选确认不改变该 family 的 q，统计显著未达 q<=0.20。",
            "bh_q_max_reported": c["bh_q_max"],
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
                "reason": "R644 是纯历史固定当前成分池 diagnostic_simulation 单候选确认研究，不产生新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "status": "not_applicable",
                "required": False,
                "reason": "R644 是全新预注册的单候选确认：primary 固定为 B_K6（K=6, w_max=1），无参数搜索、无 train 选参；K∈{5,6,7} 仅为稳健性披露，不参与选参或 gate，故不适用参数 MC 选择协议。",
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
        "R644 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
        "固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。",
        "R578 的真实 conditional 语义是逐核心因子的二元选择门控，不是对 core_score 的标量乘数：support = sum(pair votes with null state=0)/该因子 pair 数，support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。",
        "EP 权重 w_t：primary 固定为 B_K6，n_active>=6 时 w_t=1，否则 0，fallback 期（n_active<2）w_t=0；EP rank 为 null 时分子与分母同时跳过。active 期 = (Σ_active core_rank + w_t × ep_rank)/(n_active + w_t)；EP 退出期 composite 退化为纯 13 核心门控（= R630 conditional_equal）。",
        "K∈{5,6,7} 三变体各 9 run 是稳健性披露（非选参、非 gate）：只披露 validation/full/recent 超额随 K 的变化；K=6 是唯一 primary 候选。",
        "EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., definition fingerprint=sha256:93f5f75c..., direction=high/sign=+1；不重新定向或调参。",
        "结构校验：B_K6 的 9 个 run 必须与 R643B 已发布 B_K6 数字逐位一致（stats/trade_count/metrics/relative_metrics）；B_K6 在 n_active<6 的日子的 score 必须与 R630 conditional_equal score 逐位一致（分数级核对）；任一不一致即 fail-closed，不发布确认结论。",
        "static13_control 直接采用 R630 static_equal 已发布 9 run（result sha256 76dcd7b4...），并与 R636 已验证的 static13_control 9 run 逐位交叉核对；本 runner 不重跑 static13 控制，以保持 27 run 冻结设计。",
        "所有 27 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。",
        "Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。",
        "3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。",
        "BH-FDR 诚实披露：B_K6 在 R643B 4 点 family（A_wmax1/A_wmax2/B_K4/B_K6）中 q=0.2474236536 > 0.20，统计显著性未达；本轮单候选确认不改变该 family 的 q。本候选是 gate-passing 但统计边际，不得声称显著。",
        "结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。晋升需要前向 OOS。",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(f"R644 preregistration already exists: {paths['prereg']}")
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
        snapshot, runtime_binding, prepared_matrix, source_binding, universe, candidate_binding
    )
    c = _constants()
    payload = {
        "schema_version": 1,
        "research_id": "R644",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r644_bk6_confirmation.py",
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
            "conditional_injection_semantics": loaded["score_diagnostics"]["gate_semantics"],
            "score_semantics": {
                "core_rank_percentile": "(rank_average - 1) / max(n_non_null - 1, 1), clipped [0,1], direction-adjusted",
                "new_factor_rank_percentile": "same formula and MIN_CROSS_SECTION=30 as R578 core factors",
                "null_semantics": "conditional vote null macro state = 0; rank nulls skipped in weighted mean; all-null row stays null",
                "new_factors": "EP weight w_t=f(n_active) when rank non-null; never participates in pair votes",
                "active_composite": "(sum(active core ranks) + w_t * EP rank) / (n_active + w_t); EP null skipped from numerator and denominator",
                "fallback_composite": "w_t=0 in fallback, so (sum(13 core ranks)) / 13; EP fully exits (pure 13 core = R630 conditional_equal)",
                "weight_functions": loaded["score_diagnostics"]["gate_semantics"]["weight_functions"],
                "variants": list(c["variants"]),
            },
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "primary": "fixed B_K6 vs static13_control",
                "control": "R630 static_equal (static13_control)",
                "beats_checks": "primary minus control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "any_fail_conclusion": "rejected",
                "gate_table_row_count": 14,
                "prereg_gate_key_count": len(gates),
                "gate_table_row_count_note": (
                    "max_exposure_pct 与 no_leverage 合并为一条 no_leverage_max_exposure 检查，"
                    "因此 15 个 gate 字段由 14 条 admission check 承载。"
                ),
            },
            "static_control_consistency_binding": {
                "r630_result_sha256": source_binding["r630"]["result_sha256"],
                "r630_preregistration_sha256": source_binding["r630"]["preregistration_sha256"],
                "r636_result_sha256": source_binding["r636"]["result_sha256"],
                "required_run_count": 9,
                "required_fields": ["stats", "trade_count", "metrics", "control_relative_metrics"],
            },
            "structural_consistency_binding": {
                "b_k6_vs_r643b_published_b_k6": {
                    "r643b_result_sha256": source_binding["r643b"]["result_sha256"],
                    "required_run_count": 9,
                    "required_fields": ["stats", "trade_count", "metrics", "relative_metrics"],
                    "required_numbers": {
                        "full_2x_excess_hs300_annual": 0.16381958,
                        "validation_2x_excess_hs300_annual": 0.00273556,
                        "recent_2x_excess_hs300": 0.09314222,
                    },
                },
                "b_k6_n_active_lt6_vs_r630_conditional": {
                    "r630_result_sha256": source_binding["r630"]["result_sha256"],
                    "note": "分数级核对：n_active<6 的日子 B_K6 score 必须等于 R630 conditional_equal score",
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
            "fixed pool = R630 current_members.json 300 ∩ train 2022-01-05..2024-12-31 coverage >=95% (725 sessions)",
            "fixed pool selected symbols, coverage table, exclusion list and all three SHA-256 are frozen",
            "R630 full/window kline trees, v3 tree, industry hash, membership hash and 73 pair hash are bound",
            "prepared matrix symbols/dates/rows/close_sha256 and all three variant score arrays are measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "R630/R636/R638/R643B runner, preregistration and result hashes are bound; EP definition custom file and fingerprint are bound",
            "R578 73-pair support threshold 0.5, MIN_ACTIVE_FACTORS=2 fallback and null-as-zero semantics are reconstructed and matched against R630 score exactly",
            "B_K6 score on n_active<6 days equals R630 conditional_equal score exactly before any grid run (EP exit = pure gating)",
            "3 K variants × four windows × 2x/3x plus full 5x = 27 runs",
            "B_K6 9 runs must reproduce R643B published B_K6 numbers bit-for-bit (primary structural confirmation)",
            "K∈{5,6,7} robustness disclosure is not used for selection and not gated; only K=6 is primary",
            "R578/R630 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
            "BH-FDR disclosure cites R643B family q=0.247; single-candidate confirmation does not alter it",
            "pure historical data only, cutoff 2026-11-05; no forward collection, sync, scheduler or network",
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


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != "R644" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R644 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R644 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R644 prereg gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R644 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R644 historical PIT claim must be false")
    c = _constants()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R644 variants changed")
    if prereg.parameters.get("primary_variant") != c["primary_variant"]:
        raise RuntimeError("R644 primary variant changed")
    universe = _r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R644 fixed universe changed: {key}")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R644 current_members.json changed")
    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": _r630().tree_hash(paths["kline"]),
        "kline_daily_enriched_through_2026_11_05": _r630().tree_hash(
            paths["kline"], None, c["end"]
        ),
        "v3_timeseries": _r630().tree_hash(paths["v3"]),
        "membership_sha256": sha256(paths["membership"]),
        "industry_sha256": sha256(paths["industry"]),
        "confirmed_pairs_sha256": _r578().confirmed_pair_hash(
            _r578().load_confirmed_pairs(root)
        ),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R644 input changed: {key}")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _r630().tree_hash(
            paths["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R644 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R644 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R644 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R644 published source artifact bytes changed")
    candidate_binding = _candidate_binding()
    if candidate_binding != prereg.parameters["candidate_factor_binding"]:
        raise RuntimeError("R644 candidate factor definition binding changed")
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
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R644 prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R644 variant score binding mismatch")
        if loaded["score_diagnostics"] != prereg.parameters["score_diagnostics"]:
            raise RuntimeError("R644 score diagnostics changed")
        if loaded["universe"]["selected_symbols_sha256"] != universe["selected_symbols_sha256"]:
            raise RuntimeError("R644 fixed universe mismatch between builds")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R644",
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
        "expected_run_count": 27,
        "run_matrix": _run_matrix_document(),
    }


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed_panel_and_prepared(root)
    return {
        "research_id": "R644",
        "research_type": RESEARCH_TYPE,
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "score_diagnostics": loaded["score_diagnostics"],
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "candidate_factor_binding": _candidate_binding(),
        "expected_run_count": 27,
        "run_matrix": _run_matrix_document(),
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
    control_label: str = "static",
) -> dict[str, Any]:
    c = _constants()
    defensive = evaluate_gate_policy_excess(
        {"id": primary_variant, "relative_metrics": primary_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": primary_variant, "relative_metrics": primary_relative},
        capture_profile="symmetric",
    )
    stress_3x = _r554()._period_comparison(
        runs[f"{primary_variant}|full|3x"], hs300, equal_weight
    )
    stress_excess = _r630()._annualize(
        float(stress_3x["excess_hs300"]), int(stress_3x["returns_observations"])
    )
    formal = [
        runs[f"{primary_variant}|full|2x"]["formal_evidence"],
        runs[f"{primary_variant}|full|3x"]["formal_evidence"],
        runs[f"{primary_variant}|recent|2x"]["formal_evidence"],
        runs[f"{primary_variant}|validation|2x"]["formal_evidence"],
    ]
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    exposure_values = [
        float(runs[f"{variant}|full|{cost}"]["stats"].get("avg_exposure") or 0.0)
        for variant in c["variants"]
        for cost in c["costs"]["full"]
    ]
    r630_static = r630["metrics"]["variants"]["static_equal"]
    exposure_values.extend(
        float(r630_static["full"][cost]["stats"].get("avg_exposure") or 0.0)
        for cost in c["costs"]["full"]
    )
    max_avg_exposure = max(exposure_values)
    stress_key = _stress_gate_key(gates)
    checks = {
        "downside_capture_max": (
            _number(primary_relative.get("downside_capture")) is not None
            and float(primary_relative["downside_capture"]) < 1.0
        ),
        "excess_sharpe_min": (
            _number(primary_relative.get("excess_sharpe")) is not None
            and float(primary_relative["excess_sharpe"]) >= 0.4
        ),
        "formal_evidence_all_passed": all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal
        ),
        f"full_beats_{control_label}_control": float(
            primary_relative["excess_hs300_annual"]
        ) > float(control_relative["excess_hs300_annual"]),
        "full_excess_annual_min": float(primary_relative["excess_hs300_annual"]) >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        f"recent_beats_{control_label}_control": float(
            primary_relative["excess_hs300_recent"]
        ) > float(control_relative["excess_hs300_recent"]),
        "recent_excess_annual_positive": float(primary_relative["excess_hs300_recent"]) > 0.0,
        stress_key: stress_excess >= float(gates[stress_key]),
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        f"validation_beats_{control_label}_control": float(
            primary_relative["validation_excess_hs300_annual"]
        ) > float(control_relative["validation_excess_hs300_annual"]),
        "validation_excess_noise_floor": float(
            primary_relative["validation_excess_hs300_annual"]
        ) >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in _gate_table_specs(control_label, gates):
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
                row["display"] = (
                    f"{number:+.4f}" if number is not None else "null"
                )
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
            margin = stress_excess - float(threshold)
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "stress",
                "value": round(stress_excess, 8),
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "display": f"{stress_excess:+.2%}",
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
    failed_details = [
        {
            "gate": row["check"],
            "display": row["display"],
            "threshold": row["threshold"],
            "gap": row["gap"],
        }
        for row in table
        if not row["pass"]
    ]
    return {
        "primary_variant": primary_variant,
        "control_variant": control_variant,
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "table": table,
        "failed_details": failed_details,
        "primary_defensive_gate": defensive,
        "primary_symmetric_gate": symmetric,
        "stress_3x_excess_annual": round(stress_excess, 8),
        "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _window_metric(metrics: dict[str, Any], window: str) -> float:
    if window == "full":
        return float(metrics["excess_hs300_annual"])
    if window == "recent":
        return float(metrics["excess_hs300_recent"])
    if window == "validation":
        return float(metrics["validation_excess_hs300_annual"])
    raise RuntimeError(f"unknown window: {window}")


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
    }


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "formal_evidence": run["formal_evidence"],
        "manifest_sha256": run["manifest_sha256"],
        "run_id": run["run_id"],
        "metrics": run["metrics"],
    }


def _variant_public(variant: str, runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    c = _constants()
    result: dict[str, Any] = {}
    for window, costs in c["costs"].items():
        result[window] = {
            cost: _public_run(runs[f"{variant}|{window}|{cost}"]) for cost in costs
        }
    return result


def _relative_metrics_for_variant(
    variant: str,
    runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    return _r578()._relative_metrics(
        runs[f"{variant}|full|2x"],
        runs[f"{variant}|recent|2x"],
        runs[f"{variant}|validation|2x"],
        hs300,
        equal_weight,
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
    c = _constants()
    rows: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for window, costs in c["costs"].items():
        for cost in costs:
            actual = actual_runs[f"{variant}|{window}|{cost}"]
            expected = expected_variant[window][cost]
            stats_equal = actual["stats"] == expected["stats"]
            trade_equal = int(actual["trade_count"]) == int(expected["trade_count"])
            metrics_equal = actual["metrics"] == expected["metrics"]
            if not stats_equal:
                mismatches.append(f"{window}|{cost}|stats")
            if not trade_equal:
                mismatches.append(f"{window}|{cost}|trade_count")
            if not metrics_equal:
                mismatches.append(f"{window}|{cost}|metrics")
            rows.append(
                {
                    "window": window,
                    "cost": cost,
                    "stats_equal": stats_equal,
                    "trade_count_equal": trade_equal,
                    "metrics_equal": metrics_equal,
                }
            )
    relative_equal = actual_relative == expected_relative
    if not relative_equal:
        mismatches.append("relative_metrics")
    if len(rows) != 9:
        raise RuntimeError(f"R644 {label} comparison row count != 9")
    return {
        "label": label,
        "pass": not mismatches,
        "compared_run_count": len(rows),
        "mismatches": mismatches,
        "relative_metrics_equal": relative_equal,
        "rows": rows,
    }


def _static_control_crosscheck() -> dict[str, Any]:
    p = _paths()
    r630 = json.loads(p["r630_result"].read_text(encoding="utf-8"))
    r636 = json.loads(p["r636_result"].read_text(encoding="utf-8"))
    if r636["metrics"]["static_control_consistency"]["pass"] is not True:
        raise RuntimeError("R636 static control consistency is not pass")
    r630_static = r630["metrics"]["variants"]["static_equal"]
    r636_static = r636["metrics"]["variants"]["static13_control"]
    c = _constants()
    rows: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for window, costs in c["costs"].items():
        for cost in costs:
            expected = r630_static[window][cost]
            actual = r636_static[window][cost]
            stats_equal = actual["stats"] == expected["stats"]
            trade_equal = int(actual["trade_count"]) == int(expected["trade_count"])
            metrics_equal = actual["metrics"] == expected["metrics"]
            if not stats_equal:
                mismatches.append(f"{window}|{cost}|stats")
            if not trade_equal:
                mismatches.append(f"{window}|{cost}|trade_count")
            if not metrics_equal:
                mismatches.append(f"{window}|{cost}|metrics")
            rows.append(
                {
                    "window": window,
                    "cost": cost,
                    "stats_equal": stats_equal,
                    "trade_count_equal": trade_equal,
                    "metrics_equal": metrics_equal,
                }
            )
    relative_equal = (
        r630["metrics"]["control_relative_metrics"]
        == r636["metrics"]["control_relative_metrics"]
    )
    if not relative_equal:
        mismatches.append("control_relative_metrics")
    if len(rows) != 9:
        raise RuntimeError("R644 static control crosscheck row count != 9")
    return {
        "label": "static13_control_R630_vs_R636",
        "pass": not mismatches,
        "compared_run_count": len(rows),
        "mismatches": mismatches,
        "control_relative_metrics_equal": relative_equal,
        "rows": rows,
        "r630_result_sha256": sha256(p["r630_result"]),
        "r636_result_sha256": sha256(p["r636_result"]),
    }


def _select_primary_variant(points: list[dict[str, Any]]) -> dict[str, Any] | None:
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
    raw_train_2x: dict[str, dict[str, Any]],
    baseline_raw: dict[str, Any],
) -> dict[str, Any]:
    c = _constants()
    p_values: list[float] = []
    for point in points:
        variant = str(point["params"]["variant"])
        stats = _r601()._nw_one_sided(
            _r601()._daily_delta(raw_train_2x[variant], baseline_raw)
        )
        point["p_value"] = stats["p_value"]
        point["nw_t"] = stats["nw_t"]
        point["mean_daily_delta"] = stats["mean_daily_delta"]
        point["n_dates"] = stats["n_dates"]
        point["bh_p_role"] = "incremental_vs_a_wmax0_control"
        if point["p_value"] is None:
            raise RuntimeError(f"R644 missing NW p-value for {variant}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = round(float(q_value), 10) if q_value is not None else None
        if point["q_value"] is None:
            raise RuntimeError(f"R644 missing BH q-value for {point['parameter']}")
        point["bh_significant_q_le_0_20"] = float(point["q_value"]) <= c["bh_q_max"]
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    return {
        "method": "newey_west_lag20_one_sided_positive_then_benjamini_hochberg",
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "baseline": "A_wmax0 control (= R630 conditional_equal)",
        "newey_west_lag": c["nw_lag"],
        "bh_q_max_reported": c["bh_q_max"],
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "q_le_0_20": [point["parameter"] for point in points if point["bh_significant_q_le_0_20"]],
    }


def _standard_parameter_mc_diagnostic(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the generic selector as an independently visible diagnostic."""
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


def _hac_ols_beta(
    excess_returns: np.ndarray, index_returns: np.ndarray, *, lag: int = 20
) -> dict[str, Any]:
    """R637 风格的 OLS：日超额对 HS300，Bartlett Newey-West HAC，lag=20。"""
    y = np.asarray(excess_returns, dtype=np.float64)
    x = np.asarray(index_returns, dtype=np.float64)
    n = len(y)
    if n <= lag + 2 or n < 3:
        return {
            "status": "insufficient_observations",
            "observations": n,
            "newey_west_lag": lag,
            "beta": None,
            "beta_newey_west_t": None,
            "beta_p_two_sided": None,
            "alpha_daily": None,
            "alpha_annualized": None,
            "alpha_newey_west_t": None,
            "alpha_p_two_sided": None,
            "r_squared": None,
            "beta_strategy": None,
        }
    if not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
        raise RuntimeError("R644 HAC regression received non-finite returns")
    if float(np.var(x)) <= 0.0:
        raise RuntimeError("R644 HAC regression index variance is zero")
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    inv_xtx = np.linalg.inv(xtx)
    coef = inv_xtx @ design.T @ y
    residuals = y - design @ coef
    scores = design * residuals[:, None]
    meat = scores.T @ scores
    for lag_i in range(1, lag + 1):
        weight = 1.0 - lag_i / (lag + 1.0)
        left = scores[lag_i:].T @ scores[:-lag_i]
        meat += weight * (left + left.T)
    covariance = inv_xtx @ meat @ inv_xtx
    se_alpha = float(math.sqrt(max(float(covariance[0, 0]), 0.0)))
    se_beta = float(math.sqrt(max(float(covariance[1, 1]), 0.0)))
    alpha = float(coef[0])
    beta = float(coef[1])
    if se_beta == 0.0:
        raise RuntimeError("R644 HAC regression beta standard error is zero")
    beta_t = beta / se_beta
    beta_p_two = math.erfc(abs(beta_t) / math.sqrt(2.0))
    alpha_t = alpha / se_alpha if se_alpha > 0.0 else None
    alpha_p_two = math.erfc(abs(alpha_t) / math.sqrt(2.0)) if alpha_t is not None else None
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - float(np.mean(y))) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0.0 else None
    return {
        "status": "ok",
        "observations": n,
        "newey_west_lag": lag,
        "beta": round(beta, 10),
        "beta_strategy": round(beta + 1.0, 10),
        "beta_newey_west_t": round(beta_t, 8),
        "beta_p_two_sided": round(beta_p_two, 12),
        "alpha_daily": round(alpha, 12),
        "alpha_annualized": round(alpha * 252.0, 12),
        "alpha_newey_west_t": round(alpha_t, 8) if alpha_t is not None else None,
        "alpha_p_two_sided": round(alpha_p_two, 12) if alpha_p_two is not None else None,
        "r_squared": round(r_squared, 10) if r_squared is not None else None,
        "mean_daily_excess": round(float(np.mean(y)), 12),
        "mean_daily_index": round(float(np.mean(x)), 12),
    }


def _beta_alpha_validation(
    run: dict[str, Any], hs300: dict[str, float]
) -> dict[str, Any]:
    """validation 2x run 的 NW20 beta_excess/alpha_cum 分解。"""
    strategy_returns = _r554()._curve_returns(run["curve"])
    dates = sorted(set(strategy_returns) & set(hs300))
    y = np.array([strategy_returns[d] - hs300[d] for d in dates], dtype=np.float64)
    x = np.array([hs300[d] for d in dates], dtype=np.float64)
    beta = _hac_ols_beta(y, x, lag=20)
    if beta.get("status") != "ok":
        return {"status": "insufficient_observations", "beta": beta}
    n = len(y)
    beta_cum = float(beta["beta"]) * float(np.sum(x))
    alpha_cum = float(beta["alpha_daily"]) * n
    total = float(np.sum(y))
    return {
        "status": "ok",
        "observations": n,
        "beta": beta,
        "beta_cum": round(beta_cum, 10),
        "alpha_cum": round(alpha_cum, 10),
        "daily_excess_sum": round(total, 10),
        "sum_check": round(beta_cum + alpha_cum - total, 12),
    }


def _comparison_4way(relative: dict[str, Any], primary_variant: str) -> dict[str, Any]:
    p = _paths()
    r630 = json.loads(p["r630_result"].read_text(encoding="utf-8"))
    r636 = json.loads(p["r636_result"].read_text(encoding="utf-8"))
    r643b = json.loads(p["r643b_result"].read_text(encoding="utf-8"))
    rows_input = [
        ("R630 static13", r630["metrics"]["control_relative_metrics"]),
        ("R630 conditional_equal", r630["metrics"]["relative_metrics"]),
        ("R636 conditional_ep", r636["metrics"]["relative_metrics"]["conditional_ep"]),
        ("R643B A_wmax1 (R643B selected)", r643b["metrics"]["relative_metrics"]["conditional_state_ep_a_wmax1"]),
        (f"R644 {primary_variant} (primary)", relative[primary_variant]),
    ]

    def row(label: str, values: dict[str, Any]) -> dict[str, Any]:
        validation = values.get("validation_excess_hs300_annual")
        return {
            "label": label,
            "full_excess_hs300_annual": values.get("excess_hs300_annual"),
            "validation_excess_hs300_annual": validation,
            "recent_excess_hs300": values.get("excess_hs300_recent"),
            "excess_sharpe": values.get("excess_sharpe"),
            "downside_capture": values.get("downside_capture"),
            "upside_capture": values.get("upside_capture"),
            "validation_gap_to_noise_floor": (
                round(float(validation) - (-0.02), 10) if validation is not None else None
            ),
        }

    rows = [row(label, values) for label, values in rows_input]
    primary = relative[primary_variant]
    base630_cond = r630["metrics"]["relative_metrics"]
    base636 = r636["metrics"]["relative_metrics"]["conditional_ep"]
    base643b_a1 = r643b["metrics"]["relative_metrics"]["conditional_state_ep_a_wmax1"]
    deltas = {
        "vs_r630_conditional": round(
            float(primary["validation_excess_hs300_annual"])
            - float(base630_cond["validation_excess_hs300_annual"]),
            10,
        ),
        "vs_r636_conditional_ep": round(
            float(primary["validation_excess_hs300_annual"])
            - float(base636["validation_excess_hs300_annual"]),
            10,
        ),
        "vs_r643b_a_wmax1": round(
            float(primary["validation_excess_hs300_annual"])
            - float(base643b_a1["validation_excess_hs300_annual"]),
            10,
        ),
        "gap_to_minus_2pct": round(
            float(primary["validation_excess_hs300_annual"]) - (-0.02), 10
        ),
    }
    return {
        "baseline_cost": "2x",
        "noise_floor": -0.02,
        "rows": rows,
        "validation_deltas": deltas,
        "sources": {
            "r630_result_sha256": sha256(p["r630_result"]),
            "r636_result_sha256": sha256(p["r636_result"]),
            "r643b_result_sha256": sha256(p["r643b_result"]),
        },
    }


def _comparison_vs_r630(variants: dict[str, Any]) -> list[dict[str, Any]]:
    c = _constants()
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    base = r630["metrics"]["variants"]["static_equal"]
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                actual = variants[variant][window][cost]["metrics"]
                expected = base[window][cost]["metrics"]
                actual_window_excess = actual.get("excess_hs300_annual")
                expected_window_excess = expected.get("excess_hs300_annual")
                rows.append(
                    {
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                        "window_excess_hs300_annual": actual_window_excess,
                        "r630_static_window_excess_hs300_annual": expected_window_excess,
                        "delta_window_excess_hs300_annual": (
                            round(actual_window_excess - expected_window_excess, 8)
                            if actual_window_excess is not None
                            and expected_window_excess is not None
                            else None
                        ),
                        "excess_sharpe": actual.get("excess_sharpe"),
                        "r630_static_excess_sharpe": expected.get("excess_sharpe"),
                        "downside_capture": actual.get("downside_capture"),
                        "upside_capture": actual.get("upside_capture"),
                    }
                )
    return rows


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str, attachments: list[tuple[str, bytes]]) -> Any:
    """发布结果；R642 并行写 ledger 时按 5-30s 退避最多 10 次。"""
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r644_bk6_confirmation_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R644: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _mirror_gate_disclosure(
    static_relative: dict[str, Any],
    selected_relative: dict[str, Any],
    selected_variant: str,
    r630_static_published: dict[str, Any],
    c: dict[str, Any],
) -> dict[str, Any]:
    """Mirror 披露：static13_control 为 primary、选中变体为 control。

    static13_control 的 run 级数据来自 R630 已发布结果（无 curve），因此本披露
    不重算 stress 曲线，直接使用 R630 已发布 static_equal full 3x 年化超额与
    formal_evidence；这是 disclosure only，不改变 14 条 primary gate 结论。
    """
    gates = _gate_definitions()
    stress_key = _stress_gate_key(gates)
    defensive = evaluate_gate_policy_excess(
        {"id": "static13_control", "relative_metrics": static_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": "static13_control", "relative_metrics": static_relative},
        capture_profile="symmetric",
    )
    stress_excess = float(
        r630_static_published["full"]["3x"]["metrics"]["excess_hs300_annual"]
    )
    formal = [
        r630_static_published["full"]["2x"]["formal_evidence"],
        r630_static_published["full"]["3x"]["formal_evidence"],
        r630_static_published["recent"]["2x"]["formal_evidence"],
        r630_static_published["validation"]["2x"]["formal_evidence"],
    ]
    exposure_values = [
        float(r630_static_published[window][cost]["stats"].get("avg_exposure") or 0.0)
        for window in ("full",)
        for cost in c["costs"]["full"]
    ]
    max_avg_exposure = max(exposure_values)
    checks = {
        "downside_capture_max": (
            _number(static_relative.get("downside_capture")) is not None
            and float(static_relative["downside_capture"]) < 1.0
        ),
        "excess_sharpe_min": (
            _number(static_relative.get("excess_sharpe")) is not None
            and float(static_relative["excess_sharpe"]) >= 0.4
        ),
        "formal_evidence_all_passed": all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal
        ),
        f"full_beats_{selected_variant}_control": float(
            static_relative["excess_hs300_annual"]
        ) > float(selected_relative["excess_hs300_annual"]),
        "full_excess_annual_min": float(static_relative["excess_hs300_annual"]) >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        f"recent_beats_{selected_variant}_control": float(
            static_relative["excess_hs300_recent"]
        ) > float(selected_relative["excess_hs300_recent"]),
        "recent_excess_annual_positive": float(static_relative["excess_hs300_recent"]) > 0.0,
        stress_key: stress_excess >= float(gates[stress_key]),
        "upside_capture_min_defensive": (
            _number(static_relative.get("upside_capture")) is not None
            and float(static_relative["upside_capture"]) > 0.0
        ),
        f"validation_beats_{selected_variant}_control": float(
            static_relative["validation_excess_hs300_annual"]
        ) > float(selected_relative["validation_excess_hs300_annual"]),
        "validation_excess_noise_floor": float(
            static_relative["validation_excess_hs300_annual"]
        ) >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    failed_details = [
        {"gate": name, "display": "fail", "threshold": None, "gap": "FAIL"}
        for name in failed
    ]
    return {
        "primary_variant": "static13_control",
        "control_variant": selected_variant,
        "checks": checks,
        "failed": failed,
        "failed_details": failed_details,
        "pass": not failed,
        "note": (
            "disclosure only; static13_control run-level data from R630 published result "
            "(no curve); stress uses R630 published annualized full 3x excess"
        ),
        "stress_3x_excess_annual": round(stress_excess, 8),
        "max_avg_exposure_static13_full": round(max_avg_exposure, 8),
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
    primary_variant = c["primary_variant"]
    hs300 = _r554()._load_hs300_returns(service)
    equal_weight = _r554()._load_equal_weight_returns(candidate_panel)
    r630 = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    r643b = json.loads(_paths()["r643b_result"].read_text(encoding="utf-8"))

    runs: dict[str, dict[str, Any]] = {}

    def register_run(variant: str, window: str, cost: str, score_field: str) -> dict[str, Any]:
        start, end = c["windows"][window]
        label = f"r644_{variant}_{window}_{cost}"
        print(f"R644: running {label}", flush=True)
        run = _r578()._run_window(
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
            raise RuntimeError(f"R644 manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R644 run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R644 run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = run["formal_evidence"]["run_id"]
        run["metrics"] = _r630()._run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    # === 1. 3 K variants × four windows × 2x/3x + full 5x = 27 runs ===
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                register_run(variant, window, cost, c["score_fields"][variant])
    if len(runs) != 27:
        raise RuntimeError(f"R644 run count {len(runs)} != 27")

    relative: dict[str, Any] = {}
    for variant in c["variants"]:
        relative[variant] = _relative_metrics_for_variant(variant, runs, hs300, equal_weight)
    primary_relative = relative[primary_variant]
    control_relative = r630["metrics"]["control_relative_metrics"]

    # === 2. B_K6 9 runs must reproduce R643B published B_K6 bit-for-bit ===
    b_k6_vs_r643b = _compare_run_variant(
        label="b_k6_vs_r643b_published_b_k6",
        variant=primary_variant,
        actual_runs=runs,
        expected_variant=r643b["metrics"]["variants"]["conditional_state_ep_b_k6"],
        actual_relative=primary_relative,
        expected_relative=r643b["metrics"]["relative_metrics"]["conditional_state_ep_b_k6"],
    )
    if not b_k6_vs_r643b["pass"]:
        raise RuntimeError(
            f"R644 B_K6 vs R643B structural check failed: {b_k6_vs_r643b['mismatches']}"
        )
    print("R644: B_K6 9 runs match R643B published B_K6 bit-for-bit", flush=True)

    # === 3. B_K6 n_active<6 score-level check vs R630 conditional_equal ===
    exit_check = binding["score_diagnostics"]["b_k6_exit_period_vs_r630_conditional"]
    if not exit_check["exact_float_equal"]:
        raise RuntimeError(
            f"R644 B_K6 n_active<6 vs R630 conditional mismatch: {exit_check}"
        )
    print(
        f"R644: B_K6 n_active<6 score matches R630 conditional "
        f"({exit_check['rows']} rows)",
        flush=True,
    )

    # === 4. static13 control cross-check (R630 published vs R636 verified rerun) ===
    static_check = _static_control_crosscheck()
    if not static_check["pass"]:
        raise RuntimeError(f"R644 static control crosscheck failed: {static_check['mismatches']}")

    variants = {
        variant: _variant_public(variant, runs) for variant in c["variants"]
    }

    # === 5. K robustness disclosure (not selection, not gate) ===
    k_rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        rel = relative[variant]
        k_rows.append(
            {
                "variant": variant,
                "K": int(c["weight_params"][variant]["K"]),
                "validation_excess_hs300_annual": rel["validation_excess_hs300_annual"],
                "full_excess_hs300_annual": rel["excess_hs300_annual"],
                "recent_excess_hs300": rel["excess_hs300_recent"],
                "excess_sharpe": rel["excess_sharpe"],
                "train_excess_hs300_annual": runs[f"{variant}|train|2x"]["metrics"][
                    "excess_hs300_annual"
                ],
                "validation_meets_minus_2pct": float(
                    rel["validation_excess_hs300_annual"]
                )
                >= -0.02,
            }
        )
    k5_row = next(row for row in k_rows if row["K"] == 5)
    k7_row = next(row for row in k_rows if row["K"] == 7)
    if k5_row["validation_meets_minus_2pct"] and k7_row["validation_meets_minus_2pct"]:
        robustness_note = (
            "K=5 与 K=7 均满足 validation >= -2% 底线：机制对 K 阈值稳健"
            "（稳健性披露，非 gate、非选参）。"
        )
    else:
        robustness_note = (
            "仅 K=6 满足 validation >= -2% 底线：阈值敏感"
            "（稳健性披露，非 gate、非选参）。"
        )
    k_robustness = {
        "disclosure_only": True,
        "used_for_selection": False,
        "applied_as_gate": False,
        "primary_K": 6,
        "rows": k_rows,
        "validation_floor": -0.02,
        "mechanism_note": robustness_note,
    }

    # === 6. 14-gate evaluation: primary fixed B_K6 vs R630 static13 control ===
    gate = _evaluate_gate(
        runs,
        primary_variant,
        "static13_control",
        primary_relative,
        control_relative,
        hs300,
        equal_weight,
        _gate_definitions(),
        "static",
    )
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    research_gate_conclusion = (
        "admitted_on_fixed_current_universe_diagnostic_only"
        if gate["pass"]
        else "rejected_on_fixed_current_universe"
    )

    # === 6b. Mirror gate disclosure (static13_control as primary, B_K6 as control) ===
    mirror_gate = _mirror_gate_disclosure(
        control_relative,
        primary_relative,
        primary_variant,
        r630["metrics"]["variants"]["static_equal"],
        c,
    )

    # === 7. Beta/alpha (NW20) validation 2x decomposition ===
    beta_alpha_results = {
        variant: _beta_alpha_validation(runs[f"{variant}|validation|2x"], hs300)
        for variant in c["variants"]
    }
    beta_alpha_comparison = {
        "window": "validation_2x",
        "method": "newey_west_hac_lag20_ols_daily_excess_on_hs300",
        "primary_variant": primary_variant,
        "results": beta_alpha_results,
        "note": (
            "R644 不重跑 A_wmax0 baseline；B_K6 的 beta_excess/alpha_cum 为独立 NW20 分解，"
            "K=5/7 为稳健性对照。"
        ),
    }

    # === 8. 2025-08/09 monthly improvement for B_K6 validation 2x ===
    b6_validation_run = runs[f"{primary_variant}|validation|2x"]
    b6_returns = _r554()._curve_returns(b6_validation_run["curve"])
    monthly: dict[str, Any] = {}
    for label, month_start, month_end in (
        ("2025-08", date(2025, 8, 1), date(2025, 8, 31)),
        ("2025-09", date(2025, 9, 1), date(2025, 9, 30)),
    ):
        strategy_value = _r554()._period_return(b6_returns, month_start, month_end)
        hs300_value = _r554()._period_return(hs300, month_start, month_end)
        monthly[label] = {
            "strategy_return": round(strategy_value, 8),
            "hs300_return": round(hs300_value, 8),
            "excess_hs300": round(strategy_value - hs300_value, 8),
        }
    monthly_improvement = {
        "variant": primary_variant,
        "window": "validation_2x",
        "months": monthly,
    }

    # === 9. Four-way comparison and window comparison ===
    four_way = _comparison_4way(relative, primary_variant)
    window_comparison = _comparison_vs_r630(variants)

    # === 10. BH-FDR honest disclosure (cite R643B family; do not recompute) ===
    r643b_bh = r643b["metrics"]["bh_fdr"]
    b_k6_q = float(r643b_bh["q_values"]["conditional_state_ep_b_k6"])
    b_k6_p = float(r643b_bh["p_values"]["conditional_state_ep_b_k6"])
    bh_disclosure = {
        "source_family": "R643B 4 点 family",
        "family_parameters": r643b_bh.get("family_parameters"),
        "family_size": r643b_bh.get("family_size"),
        "method": r643b_bh.get("method"),
        "baseline": r643b_bh.get("baseline"),
        "b_k6_p_value": b_k6_p,
        "b_k6_q_value": b_k6_q,
        "bh_q_max_reported": c["bh_q_max"],
        "b_k6_q_le_0_20": b_k6_q <= c["bh_q_max"],
        "single_candidate_confirmation": True,
        "changes_r643b_family_q": False,
        "statement": (
            f"B_K6 在 R643B 4 点 family 中 p={b_k6_p:.10f}、q={b_k6_q:.10f} > 0.20；"
            "本轮单候选确认不改变该 family 的 q。统计显著性未达 q<=0.20，"
            "本候选是 gate-passing 但统计边际，不得声称显著。"
        ),
    }

    # === 11. Standard validation receipt (parameter_mc not applicable: no search) ===
    standard_validation_declaration = scientific_design()["standard_validation"]
    standard_validation = build_standard_validation_receipt(
        standard_validation_declaration["gbm"],
        standard_validation_declaration["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        standard_validation, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R644 standard validation failed: {checked['errors']}")

    negative: list[str] = []
    if gate["failed"]:
        negative.extend(
            f"B_K6 rejected: {row['gate']}={row['display']} ({row['gap']})"
            for row in gate["failed_details"]
        )
    else:
        negative.append("B_K6: all 14 primary checks passed (diagnostic only)")
    negative.append(
        "B_K6 9 runs matched R643B published B_K6 bit-for-bit: "
        + str(b_k6_vs_r643b["pass"])
    )
    negative.append(
        "B_K6 n_active<6 matched R630 conditional score: "
        + str(exit_check["exact_float_equal"])
    )
    if mirror_gate["failed"]:
        negative.extend(
            f"mirror static13_control {row['gate']}: {row['display']}; {row['gap']}"
            for row in mirror_gate["failed_details"]
        )
    else:
        negative.append("mirror static13_control: all 14 mirror checks passed (disclosure only)")
    negative.append(k_robustness["mechanism_note"])
    negative.append(
        f"BH-FDR honesty: B_K6 q={b_k6_q:.6f} > 0.20 in R643B 4-point family; "
        "single-candidate confirmation does not change it; statistically marginal, not significant."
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
            "b_k6_vs_r643b_published_b_k6": b_k6_vs_r643b,
            "b_k6_n_active_lt6_vs_r630_conditional": exit_check,
            "static13_control_r630_vs_r636": static_check,
        },
        "score_diagnostics": binding["score_diagnostics"],
        "k_robustness": k_robustness,
        "gate": gate,
        "mirror_gate": mirror_gate,
        "four_way_comparison": four_way,
        "window_comparison": window_comparison,
        "beta_alpha_comparison": beta_alpha_comparison,
        "monthly_improvement": monthly_improvement,
        "bh_fdr_disclosure": bh_disclosure,
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "standard_validation": standard_validation,
        "run_count": len(runs),
        "run_matrix": _run_matrix_document(),
        "run_manifests": [
            {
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
        ],
        "max_avg_exposure_all_full_runs": gate["max_avg_exposure_all_full_runs"],
    }
    gate_results: dict[str, Any] = {
        "primary_variant": primary_variant,
        "control_variant": "static13_control",
        "checks": gate["checks"],
        "failed": gate["failed"],
        "pass": gate["pass"],
        "failed_gates": gate["failed_details"],
        "gate_table": gate["table"],
        "primary_defensive_gate": gate["primary_defensive_gate"],
        "primary_symmetric_gate": gate["primary_symmetric_gate"],
        "stress_3x_excess_annual": gate["stress_3x_excess_annual"],
        "max_avg_exposure_all_full_runs": gate["max_avg_exposure_all_full_runs"],
        "gate_definitions": _gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "mirror_gate": mirror_gate,
        "research_gate_conclusion": research_gate_conclusion,
    }
    payload_for_md = {
        "research_id": "R644",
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
            "research_id": "R644",
            "research_type": RESEARCH_TYPE,
            "runner": "scripts/research_r644_bk6_confirmation.py",
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(_paths()["r630_result"]),
                sha256(_paths()["r636_result"]),
                sha256(_paths()["r638_result"]),
                sha256(_paths()["r643b_result"]),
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
        attachments=[],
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
    gate_results = payload["gate_results"]
    c = _constants()
    primary = c["primary_variant"]
    structural = metrics["structural_checks"]
    gate = metrics["gate"]
    mirror = metrics["mirror_gate"]
    robot = metrics["k_robustness"]
    bh = metrics["bh_fdr_disclosure"]
    lines = [
        "# R644 — B_K6 单候选预注册确认 + K 阈值稳健性",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> Primary：`{primary}`（K=6, w_max=1，唯一预注册候选）。结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 固定池直接复用 R630：{metrics['universe']['summary']['selected_count']} 只；symbol hash `{metrics['universe']['selected_symbols_sha256']}`。",
        f"- **B_K6 9 run 与 R643B 已发布 B_K6 逐位一致**：`{structural['b_k6_vs_r643b_published_b_k6']['pass']}`（mismatches={structural['b_k6_vs_r643b_published_b_k6']['mismatches']}）。",
        f"- **B_K6 n_active<6 的 score 与 R630 conditional_equal 一致**（EP 退出期=纯门控）：`{structural['b_k6_n_active_lt6_vs_r630_conditional']['exact_float_equal']}`（{structural['b_k6_n_active_lt6_vs_r630_conditional']['rows']} 行，null_mismatch={structural['b_k6_n_active_lt6_vs_r630_conditional']['null_mismatch_rows']}）。",
        f"- R630 static13 control 9 run 与 R636 已验证 static13_control 交叉核对：`{structural['static13_control_r630_vs_r636']['pass']}`。",
        f"- **B_K6 14 条 gate：通过 `{sum(1 for value in gate['checks'].values() if value)}` / 失败 `{sum(1 for value in gate['checks'].values() if not value)}`**；结论 `{payload['research_gate_conclusion']}`。",
        f"- validation 2x 超额 `{_fmt_percent(metrics['relative_metrics'][primary]['validation_excess_hs300_annual'])}`（距 -2% 底线 `{_fmt_percent(metrics['four_way_comparison']['validation_deltas']['gap_to_minus_2pct'])}`）；full `{_fmt_percent(metrics['relative_metrics'][primary]['excess_hs300_annual'])}`；recent `{_fmt_percent(metrics['relative_metrics'][primary]['excess_hs300_recent'])}`；train `{_fmt_percent(robot['rows'][1]['train_excess_hs300_annual'])}`。",
        f"- K 稳健性：{robot['mechanism_note']}",
        f"- BH-FDR 诚实披露：{bh['statement']}",
        "",
        "## 结构校验（必须先过）",
        "",
        "| check | pass | compared runs/rows | mismatches |",
        "| --- | --- | ---: | --- |",
        f"| B_K6 vs R643B published B_K6（9 run 逐位） | {structural['b_k6_vs_r643b_published_b_k6']['pass']} | {structural['b_k6_vs_r643b_published_b_k6']['compared_run_count']} | {structural['b_k6_vs_r643b_published_b_k6']['mismatches']} |",
        f"| B_K6 n_active<6 vs R630 conditional_equal（分数级） | {structural['b_k6_n_active_lt6_vs_r630_conditional']['exact_float_equal']} | {structural['b_k6_n_active_lt6_vs_r630_conditional']['rows']} | {structural['b_k6_n_active_lt6_vs_r630_conditional']['null_mismatch_rows']} null |",
        f"| R630 static vs R636 static13_control | {structural['static13_control_r630_vs_r636']['pass']} | {structural['static13_control_r630_vs_r636']['compared_run_count']} | {structural['static13_control_r630_vs_r636']['mismatches']} |",
        "",
        "## Primary B_K6 — 14 gate 逐条判定",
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
        f"- gate 表行数：`{gate_results['gate_table_row_count']}`；prereg gate key 数：`{gate_results['prereg_gate_key_count']}`（15 个字段承载 14 条 admission check，与 R578/R630 原样一致）。",
        f"- stress gate 3x full 年化超额：`{_fmt_percent(gate['stress_3x_excess_annual'])}`；max avg exposure（全部 full run）：`{gate['max_avg_exposure_all_full_runs']:.4f}`。",
        "",
        "## K 稳健性披露（K∈{5,6,7}，非选参、非 gate）",
        "",
        "| K | variant | validation excess | full excess (2x) | recent excess (2x) | excess Sharpe | train excess (2x) | validation >= -2% |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in robot["rows"]:
        lines.append(
            f"| {row['K']} | {row['variant']} | {_fmt_percent(row['validation_excess_hs300_annual'])} | "
            f"{_fmt_percent(row['full_excess_hs300_annual'])} | {_fmt_percent(row['recent_excess_hs300'])} | "
            f"{_fmt_num(row['excess_sharpe'])} | {_fmt_percent(row['train_excess_hs300_annual'])} | "
            f"{row['validation_meets_minus_2pct']} |"
        )
    lines += [
        "",
        f"- {robot['mechanism_note']}",
        "",
        "## 变体 × 窗口 × 成本数字",
        "",
        "| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                row = metrics["variants"][variant][window][cost]
                stats, m = _row_stats(row)
                lines.append(
                    f"| {variant} | {window} | {cost} | {_fmt_percent(stats.get('total_return'))} | {_fmt_percent(stats.get('annual_return'))} | "
                    f"{_fmt_num(stats.get('sharpe'))} | {_fmt_percent(stats.get('max_drawdown'))} | "
                    f"{_fmt_percent(m.get('excess_hs300_annual'))} | {_fmt_percent(m.get('excess_hs300_recent'))} | "
                    f"{_fmt_percent(m.get('validation_excess_hs300_annual'))} | {_fmt_num(m.get('excess_sharpe'))} | "
                    f"{_fmt_num(m.get('downside_capture'))} | {_fmt_num(m.get('upside_capture'))} |"
                )
    lines += [
        "",
        "## 四方对照（validation / full / recent）",
        "",
        "| row | full excess | validation excess | recent excess | gap to -2% | excess Sharpe | downside | upside |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["four_way_comparison"]["rows"]:
        lines.append(
            f"| {row['label']} | {_fmt_percent(row['full_excess_hs300_annual'])} | {_fmt_percent(row['validation_excess_hs300_annual'])} | "
            f"{_fmt_percent(row['recent_excess_hs300'])} | {_fmt_percent(row['validation_gap_to_noise_floor'])} | "
            f"{_fmt_num(row['excess_sharpe'])} | {_fmt_num(row['downside_capture'])} | {_fmt_num(row['upside_capture'])} |"
        )
    lines += [
        "",
        f"- validation 差：vs R630 conditional `{_fmt_percent(metrics['four_way_comparison']['validation_deltas']['vs_r630_conditional'])}`；"
        f"vs R636 conditional_ep `{_fmt_percent(metrics['four_way_comparison']['validation_deltas']['vs_r636_conditional_ep'])}`；"
        f"vs R643B A_wmax1 `{_fmt_percent(metrics['four_way_comparison']['validation_deltas']['vs_r643b_a_wmax1'])}`。",
        "",
        "## n_active 分布与 EP 权重（额外披露）",
        "",
        "### validation 期 n_active 分布",
        "",
        "| n_active | rows |",
        "| ---: | ---: |",
    ]
    for item in metrics["score_diagnostics"]["validation_active_distribution"]:
        lines.append(f"| {item['_n_active']} | {item['len']} |")
    lines += [
        "",
        "### EP 平均权重 w_t（按窗口；B_K6 的均值即 EP 开启日占比）",
        "",
        "| window | " + " | ".join(c["variants"]) + " |",
        "| --- | " + " | ".join(["---:"] * len(c["variants"])) + " |",
    ]
    for window, item in metrics["score_diagnostics"]["ep_mean_weight_by_window"].items():
        lines.append(
            f"| {window} | " + " | ".join(f"{item[variant]:.4f}" for variant in c["variants"]) + " |"
        )
    fallback_parts = []
    for window, item in metrics["score_diagnostics"]["fallback_by_window"].items():
        fallback_parts.append(
            f"{window}={item['fallback_rows']}/{item['rows']}"
            + (f" ({item['fallback_share']:.2%})" if isinstance(item.get("fallback_share"), (int, float)) else "")
        )
    lines.append(f"- fallback 频率：{'; '.join(fallback_parts)}。")
    lines += [
        "",
        "## beta/alpha（NW20）validation 分解",
        "",
        "- 模型：日超额 = alpha + beta_excess × HS300 日收益，Bartlett Newey-West HAC lag=20。",
    ]
    for variant in c["variants"]:
        item = metrics["beta_alpha_comparison"]["results"][variant]
        if item.get("status") == "ok":
            lines.append(
                f"- `{variant}`：beta_excess=`{_fmt_num(item['beta']['beta'])}`，alpha_cum=`{_fmt_percent(item['alpha_cum'])}`，beta_cum=`{_fmt_percent(item['beta_cum'])}`，NW20 t(beta)=`{_fmt_num(item['beta']['beta_newey_west_t'])}`。"
            )
        else:
            lines.append(f"- `{variant}`：`{item.get('status')}`。")
    lines += [
        "",
        "## 2025-08 / 2025-09 月度改善（B_K6 validation 2x）",
        "",
        "| month | strategy return | HS300 return | excess |",
        "| --- | ---: | ---: | ---: |",
    ]
    for label, item in metrics["monthly_improvement"]["months"].items():
        lines.append(
            f"| {label} | {_fmt_percent(item['strategy_return'])} | {_fmt_percent(item['hs300_return'])} | {_fmt_percent(item['excess_hs300'])} |"
        )
    lines += [
        "",
        "## BH-FDR 诚实披露",
        "",
        f"- 来源：{bh['source_family']}（{', '.join(bh['family_parameters'] or [])}）。",
        f"- B_K6 p=`{bh['b_k6_p_value']:.10f}`，q=`{bh['b_k6_q_value']:.10f}`，q<=0.20：`{bh['b_k6_q_le_0_20']}`。",
        f"- {bh['statement']}",
        "",
        "## 标准验证",
        "",
        f"- `standard_validation.gbm.status`：`{metrics['standard_validation']['gbm']['status']}`（required=`{metrics['standard_validation']['gbm']['required']}`）。",
        f"- `standard_validation.parameter_mc.status`：`{metrics['standard_validation']['parameter_mc']['status']}`（required=`{metrics['standard_validation']['parameter_mc']['required']}`）。",
        f"- 理由：{metrics['standard_validation']['parameter_mc']['reason']}",
        "",
        "## Mirror gate 披露（static13_control 为 primary 的反向检查，仅披露）",
        "",
        f"- pass=`{mirror['pass']}`，failed=`{mirror['failed']}`；不改变 primary 14 gate 结论。",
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
        f"- 综合结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。这是固定当前成分池上的历史诊断；survivorship_bias=acknowledged、historical_pit_claim=false，不构成 active、订单、纸面目标或生产准入；晋升需要前向 OOS。",
        "",
        f"生成时间：`{payload['generated_at']}`",
        "",
    ]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R644",
        "round": "R644",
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
        payload["attempted_preregistration_sha256"] = verify_sidecar(_paths()["prereg"])
    except Exception:
        pass
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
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
    if args.design_check:
        print(json.dumps(design_check(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R644 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R644 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R644",
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "primary_variant": payload["gate_results"]["primary_variant"],
                "structural_checks": {
                    key: {
                        "pass": value.get("pass", value.get("exact_float_equal")),
                        "mismatches": value.get("mismatches", value.get("null_mismatch_rows")),
                    }
                    for key, value in payload["metrics"]["structural_checks"].items()
                },
                "gate_checks": payload["gate_results"]["checks"],
                "failed": payload["gate_results"]["failed"],
                "relative_metrics": {
                    variant: {
                        key: payload["metrics"]["relative_metrics"][variant][key]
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
