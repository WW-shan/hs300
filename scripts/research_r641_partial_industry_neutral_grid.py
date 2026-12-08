#!/usr/bin/env python3
"""R641: 部分行业中性化强度网格（alpha-beta 权衡曲线）。

纯历史 diagnostic_simulation。复用 R630 的固定 283 只当前成分池、四窗口
prepared matrix、执行参数、成本轴、manifest/证据绑定和 R578 正式回测
helper；把 R630 static_equal 的全池 rank 与 R639 的行业内 rank 按冻结
λ 混合：(1-λ)×全池 rank + λ×行业内 rank（方向调整后、逐因子逐日）。

λ=0 必须与 R630 static_equal 9 run 逐位一致；
λ=1 必须与 R639 static13_industry_neutral 9 run 逐位一致。
3 个预注册 λ∈{0.25,0.5,0.75} 仅用 train 2x 超额 Sharpe 选参，
validation 确认，recent/full 披露；BH-FDR 跨 3 点作多重比较诊断。

不采集、不同步、不定时、不联网、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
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
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.backtest.evidence import runtime_version  # noqa: E402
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
    "r641_partial_industry_neutral_grid_preregistration.json"
)


def _path() -> Path:
    return ROOT / RESEARCH_PREREGISTRATION


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": _path(),
        "result": research / "r641_partial_industry_neutral_grid_result.json",
        "markdown": research / "r641_partial_industry_neutral_grid_result.md",
        "attempt": research / "r641_attempt1_failure.json",
        "kline": ROOT / "data" / "kline_daily_enriched",
        "kline_raw": ROOT / "data" / "kline_daily",
        "v3": ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "current_members": ROOT / "data" / "hs300" / "current_members.json",
        "matrix_generation": ROOT / "data" / ".matrix_generation_stock.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r637a_prereg": research / "r637a_validation_failure_attribution_preregistration.json",
        "r637a_result": research / "r637a_validation_failure_attribution_result.json",
        "r637a_markdown": research / "r637a_validation_failure_attribution_result.md",
        "r637a_runner": ROOT / "scripts" / "research_r637a_validation_failure_attribution.py",
        "r639_prereg": research / "r639_industry_neutral_score_preregistration.json",
        "r639_result": research / "r639_industry_neutral_score_result.json",
        "r639_markdown": research / "r639_industry_neutral_score_result.md",
        "r639_runner": ROOT / "scripts" / "research_r639_industry_neutral_score.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


def _constants() -> dict[str, Any]:
    costs = {
        "full": ("2x", "3x", "5x"),
        "train": ("2x", "3x"),
        "validation": ("2x", "3x"),
        "recent": ("2x", "3x"),
    }
    windows = {
        "full": (date(2022, 5, 5), date(2026, 11, 5)),
        "train": (date(2022, 5, 5), date(2024, 12, 31)),
        "validation": (date(2025, 1, 1), date(2025, 10, 13)),
        "recent": (date(2025, 10, 14), date(2026, 11, 5)),
    }
    grid_lambdas = (0.25, 0.5, 0.75)
    control_lambda = 0.0
    reference_lambda = 1.0
    all_lambdas = (control_lambda, *grid_lambdas, reference_lambda)
    lambda_tags = {0.0: "0", 0.25: "0_25", 0.5: "0_5", 0.75: "0_75", 1.0: "1"}
    variant_ids = {
        0.0: "static13_control",
        0.25: "partial_neutral_lambda_0_25",
        0.5: "partial_neutral_lambda_0_5",
        0.75: "partial_neutral_lambda_0_75",
        1.0: "static13_industry_neutral_lambda_1",
    }
    score_fields = {
        lam: f"r641_partial_neutral_lambda_{lambda_tags[lam]}_score"
        for lam in all_lambdas
    }
    run_matrix = tuple(
        (variant_ids[lam], window, costs[window])
        for lam in all_lambdas
        for window in ("full", "train", "validation", "recent")
    )
    return {
        "research_id": "R641",
        "runner": "scripts/research_r641_partial_industry_neutral_grid.py",
        "start": windows["full"][0],
        "train_end": windows["train"][1],
        "validation_start": windows["validation"][0],
        "validation_end": windows["validation"][1],
        "recent_start": windows["recent"][0],
        "end": windows["full"][1],
        "coverage_start": date(2022, 1, 5),
        "coverage_end": date(2024, 12, 31),
        "coverage_threshold": 0.95,
        "expected_current_members": 300,
        "expected_any_kline": 297,
        "expected_fixed_symbols": 283,
        "expected_excluded": 17,
        "expected_zero_kline": ["001280.SZ", "002294.SZ", "600930.SH"],
        "expected_prepared_dates": {
            "full": 1169,
            "train": 725,
            "validation": 265,
            "recent": 338,
        },
        "pit_end": "2026-11-05",
        "costs": costs,
        "windows": windows,
        "grid_lambdas": grid_lambdas,
        "control_lambda": control_lambda,
        "reference_lambda": reference_lambda,
        "all_lambdas": all_lambdas,
        "variant_ids": variant_ids,
        "score_fields": score_fields,
        "primary_variants": tuple(variant_ids[lam] for lam in grid_lambdas),
        "control_variant": variant_ids[control_lambda],
        "reference_variant": variant_ids[reference_lambda],
        "run_matrix": run_matrix,
        "expected_run_count": 45,
        "industry_min_bucket": 5,
        "expected_industry_sha256": "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f",
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        "variant_descriptions": {
            variant_ids[0.0]: "R630 static_equal 原样（λ=0 结构对照）：13 因子全池 rank percentile 等权 core_score",
            variant_ids[0.25]: "部分行业中性化 λ=0.25：逐因子 (1-λ)×全池 rank + λ×行业内 rank（<5 回退全池），等权",
            variant_ids[0.5]: "部分行业中性化 λ=0.50：逐因子 (1-λ)×全池 rank + λ×行业内 rank（<5 回退全池），等权",
            variant_ids[0.75]: "部分行业中性化 λ=0.75：逐因子 (1-λ)×全池 rank + λ×行业内 rank（<5 回退全池），等权",
            variant_ids[1.0]: "R639 static13_industry_neutral 原样（λ=1 第二重结构对照）：逐因子行业内 rank（<5 回退全池），等权",
        },
        "lambda_tags": lambda_tags,
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _series_digest(series: pl.Series) -> str:
    return _r630().array_digest(series.cast(pl.Float64).to_numpy())


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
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


def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


def _r578() -> Any:
    return _r630().R578


def _r554() -> Any:
    return _r630().R554


def _r601() -> Any:
    return _load_module("research_r601_r578_parameter_grid")


def _r637a() -> Any:
    return _load_module("research_r637a_validation_failure_attribution")


def _tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    return _r630().tree_hash(root, start, end)


def _runtime_binding() -> dict[str, Any]:
    binding = _r630()._runtime_binding()
    return {
        "application": binding.get("application"),
        "python": binding.get("python"),
        "polars": binding.get("polars"),
        "numpy": binding.get("numpy"),
        "code_sha256": binding.get("code_sha256"),
        "files": binding.get("files"),
        "required_files": binding.get("required_files"),
        "measured_before_any_return_run": True,
    }


def _source_binding() -> dict[str, Any]:
    paths = _paths()
    items = {
        "r630": (paths["r630_prereg"], paths["r630_result"], paths["r630_markdown"], paths["r630_runner"]),
        "r637a": (paths["r637a_prereg"], paths["r637a_result"], paths["r637a_markdown"], paths["r637a_runner"]),
        "r639": (paths["r639_prereg"], paths["r639_result"], paths["r639_markdown"], paths["r639_runner"]),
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


def _matrix_generation() -> dict[str, Any]:
    path = _paths()["matrix_generation"]
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "state": payload.get("state"),
        "generation": payload.get("generation"),
        "base_generation": payload.get("base_generation"),
        "updated_at_ns": payload.get("updated_at_ns"),
        "range_generations": payload.get("range_generations"),
        "file_sha256": sha256(path),
    }


def _industry_binding() -> dict[str, Any]:
    path = _paths()["industry"]
    actual = sha256(path)
    expected = _constants()["expected_industry_sha256"]
    if actual != expected:
        raise RuntimeError(f"R641 industry_history changed: {actual} != {expected}")
    industry = pl.read_parquet(path).select(
        pl.col("symbol").cast(pl.String),
        pl.col("effective_date").cast(pl.Date),
        pl.col("industry_pit").cast(pl.String),
    ).sort(["symbol", "effective_date"])
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": actual,
        "rows": industry.height,
        "symbols": int(industry["symbol"].n_unique()),
        "industries": int(industry["industry_pit"].n_unique()),
        "effective_date_min": str(industry["effective_date"].min()),
        "effective_date_max": str(industry["effective_date"].max()),
        "method": "r526 industry_history as-of join on (symbol, date), backward effective_date; 行业分类为重建 proxy，不是严格发布时点 vintage",
    }


def _component_names(factor: str) -> tuple[str, str]:
    return (
        f"_r641_full_rank_{factor}",
        f"_r641_industry_rank_{factor}",
    )


def _rank_component_exprs(
    column: str,
    direction: str,
    *,
    bucket_column: str = "_industry_bucket",
    min_bucket: int,
) -> tuple[pl.Expr, pl.Expr]:
    """全池与“行业内 rank（<5 回退全池）”两列，口径与 R578/R639 一致。

    full rank 精确复刻 R630 static core_score 的
    (rank_average-1)/max(n_non_null-1,1)，clip[0,1]，方向调整；
    industry rank 精确复刻 R639 的行业内 percentile 与 <5 回退规则。
    两者均为 null 当且仅当因子值 null 或当日全池有效标的数 <30。
    """
    full_alias, industry_alias = _component_names(column)
    full_count = pl.col(column).is_not_null().sum().over("date")
    full_rank = pl.col(column).rank(method="average").over("date")
    full_percentile = (
        ((full_rank - 1.0) / (full_count - 1.0).clip(lower_bound=1.0))
        .clip(0.0, 1.0)
    )
    full_directional = (
        full_percentile if direction == "high" else 1.0 - full_percentile
    )
    industry_count = (
        pl.col(column).is_not_null().sum().over(["date", bucket_column])
    )
    industry_rank = pl.col(column).rank(method="average").over(
        ["date", bucket_column]
    )
    industry_percentile = (
        ((industry_rank - 1.0) / (industry_count - 1.0).clip(lower_bound=1.0))
        .clip(0.0, 1.0)
    )
    industry_directional = (
        industry_percentile
        if direction == "high"
        else 1.0 - industry_percentile
    )
    use_industry = (pl.col(bucket_column) != "__UNKNOWN__") & (
        industry_count >= min_bucket
    )
    eligible = pl.col(column).is_not_null() & (full_count >= 30)
    full_expr = (
        pl.when(eligible)
        .then(full_directional)
        .otherwise(None)
        .cast(pl.Float64)
        .alias(full_alias)
    )
    industry_expr = (
        pl.when(eligible)
        .then(
            pl.when(use_industry)
            .then(industry_directional)
            .otherwise(full_directional)
        )
        .otherwise(None)
        .cast(pl.Float64)
        .alias(industry_alias)
    )
    return full_expr, industry_expr


def _factor_fallback_stats(
    frame: pl.DataFrame,
    factor: str,
    *,
    min_bucket: int,
) -> dict[str, Any]:
    """记录某因子在给定 frame（已按窗口过滤）内的行业 rank 回退频率。"""
    full_count = pl.col(factor).is_not_null().sum().over("date")
    industry_count = (
        pl.col(factor).is_not_null().sum().over(["date", "_industry_bucket"])
    )
    eligible = pl.col(factor).is_not_null() & (full_count >= 30)
    use_industry = (pl.col("_industry_bucket") != "__UNKNOWN__") & (
        industry_count >= min_bucket
    )
    fallback = eligible & (~use_industry)
    counts = frame.select(
        eligible.sum().alias("eligible_symbol_days"),
        fallback.sum().alias("fallback_symbol_days"),
    ).row(0, named=True)
    eligible_count = int(counts["eligible_symbol_days"] or 0)
    fallback_count = int(counts["fallback_symbol_days"] or 0)
    buckets = (
        frame.filter(pl.col(factor).is_not_null())
        .group_by(["date", "_industry_bucket"])
        .agg(pl.len().alias("n"))
    )
    bucket_count = buckets.height
    small_bucket_count = int(buckets.filter(pl.col("n") < min_bucket).height)
    small_bucket_rows = int(
        buckets.filter(pl.col("n") < min_bucket)["n"].sum() or 0
    )
    valid_rows = int(frame.select(pl.col(factor).is_not_null().sum()).item() or 0)
    return {
        "eligible_symbol_days": eligible_count,
        "fallback_symbol_days": fallback_count,
        "fallback_rate": round(fallback_count / eligible_count, 10)
        if eligible_count
        else None,
        "bucket_count": bucket_count,
        "small_bucket_count": small_bucket_count,
        "small_bucket_share": round(small_bucket_count / bucket_count, 10)
        if bucket_count
        else None,
        "small_bucket_row_share": round(small_bucket_rows / valid_rows, 10)
        if valid_rows
        else None,
    }


def _blend_expr(
    full_column: str,
    industry_column: str,
    lam: float,
    alias: str,
) -> pl.Expr:
    weight = float(lam)
    return (
        pl.when(pl.col(full_column).is_not_null())
        .then(
            (1.0 - weight) * pl.col(full_column)
            + weight * pl.col(industry_column)
        )
        .otherwise(None)
        .cast(pl.Float64)
        .alias(alias)
    )


def _build_partial_neutral_scores(
    root: Path,
    fixed_symbols: list[str],
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """构造 λ=0..1 的部分行业中性化 13 因子等权分数。"""
    del fixed_symbols, panel
    constants = _constants()
    r578 = _r578()
    factor_frame = r578._load_factor_frame(root)
    base = (
        candidate_panel.select("symbol", "date", "industry_l1")
        .join(factor_frame, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    if base.height != candidate_panel.height:
        raise RuntimeError(
            f"R641 partial neutral base row count changed: {base.height} != {candidate_panel.height}"
        )
    if base.select(["symbol", "date"]).is_duplicated().any():
        raise RuntimeError("R641 partial neutral base has duplicate symbol/date")
    base = base.with_columns(
        pl.coalesce([pl.col("industry_l1"), pl.lit("__UNKNOWN__")]).alias(
            "_industry_bucket"
        )
    )

    min_bucket = int(constants["industry_min_bucket"])
    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    component_exprs: list[pl.Expr] = []
    for factor_id in factor_ids:
        direction = str(r578.FACTOR_DIRECTIONS[factor_id])
        component_exprs.extend(
            _rank_component_exprs(
                factor_id,
                direction,
                min_bucket=min_bucket,
            )
        )
    base = base.with_columns(component_exprs)

    scored = base.select("symbol", "date")
    for lam in constants["all_lambdas"]:
        tag = constants["lambda_tags"][lam]
        blend_columns: list[str] = []
        blend_exprs: list[pl.Expr] = []
        for factor_id in factor_ids:
            full_column, industry_column = _component_names(factor_id)
            blend_alias = f"_r641_blend_{tag}_{factor_id}"
            blend_columns.append(blend_alias)
            blend_exprs.append(
                _blend_expr(full_column, industry_column, lam, blend_alias)
            )
        score_field = constants["score_fields"][lam]
        score_expr = (
            pl.mean_horizontal([pl.col(column) for column in blend_columns])
            * 100.0
        )
        scored_lambda = (
            base.with_columns(blend_exprs)
            .select(
                "symbol",
                "date",
                score_expr.cast(pl.Float64).alias(score_field),
            )
        )
        scored = scored.join(
            scored_lambda, on=["symbol", "date"], how="left", validate="1:1"
        )
    if scored.height != base.height:
        raise RuntimeError("R641 partial neutral score row count changed")
    if scored.select(["symbol", "date"]).is_duplicated().any():
        raise RuntimeError("R641 partial neutral scores have duplicate symbol/date")

    window_stats: dict[str, Any] = {}
    for window, (start, end) in constants["windows"].items():
        window_frame = base.filter(
            (pl.col("date") >= pl.lit(start)) & (pl.col("date") <= pl.lit(end))
        )
        window_stats[window] = {
            factor_id: _factor_fallback_stats(
                window_frame, factor_id, min_bucket=min_bucket
            )
            for factor_id in factor_ids
        }
    full_frame = base.filter(
        (pl.col("date") >= pl.lit(constants["start"]))
        & (pl.col("date") <= pl.lit(constants["end"]))
    )
    full_stats = {
        factor_id: _factor_fallback_stats(
            full_frame, factor_id, min_bucket=min_bucket
        )
        for factor_id in factor_ids
    }
    industry_null = int(base.select(pl.col("industry_l1").is_null().sum()).item())
    score_all = scored.select(
        *[pl.col(constants["score_fields"][lam]) for lam in constants["all_lambdas"]]
    )
    full_period_scored = scored.filter(
        (pl.col("date") >= pl.lit(constants["start"]))
        & (pl.col("date") <= pl.lit(constants["end"]))
    )
    full_period_scores = full_period_scored.select(
        *[pl.col(constants["score_fields"][lam]) for lam in constants["all_lambdas"]]
    )
    coverage_by_lambda: dict[str, Any] = {}
    for lam in constants["all_lambdas"]:
        score_field = constants["score_fields"][lam]
        full_non_null = int(full_period_scores[score_field].is_not_null().sum())
        all_non_null = int(score_all[score_field].is_not_null().sum())
        coverage_by_lambda[score_field] = {
            "lambda": lam,
            "full_period_rows": full_period_scored.height,
            "full_period_non_null": full_non_null,
            "full_period_non_null_ratio": round(
                full_non_null / full_period_scored.height, 10
            )
            if full_period_scored.height
            else None,
            "all_rows": scored.height,
            "all_non_null": all_non_null,
        }
    diagnostics = {
        "method": (
            "13 个核心因子逐日分别计算全池 rank percentile 与行业内 rank "
            "percentile（均方向调整）；再按冻结 λ 逐因子混合 "
            "(1-λ)×全池 + λ×行业内；行业内有效标的数 <5 回退全池；"
            "最后 13 因子等权 mean_horizontal ×100"
        ),
        "blend_formula": "(1-lambda) * full_pool_rank_percentile + lambda * industry_rank_percentile",
        "rank_formula": "(rank_average - 1) / max(n_non_null - 1, 1), clip [0,1], direction-adjusted",
        "direction_adjustment": "high: p; low: 1-p；全池与行业内各自方向调整后再混合",
        "aggregation": "mean_horizontal across 13 factor blended ranks ×100",
        "min_industry_bucket": min_bucket,
        "bucket_size_definition": "行业内当日该因子非空有效标的数",
        "fallback_rule": (
            "industry_count < 5 或 industry_l1 为空 → 使用全池 rank percentile；"
            "全池有效标的数 <30 时仍为 null"
        ),
        "null_semantics": "参与混合的全池/行业 rank 均 null 时该因子 null；mean_horizontal 跳过 null；全部 null 时分数 null",
        "industry_l1_null_symbol_days": industry_null,
        "industry_l1_null_ratio": round(industry_null / base.height, 10)
        if base.height
        else None,
        "score_rows_all": scored.height,
        "score_rows_full_period": full_period_scored.height,
        "coverage_by_lambda": coverage_by_lambda,
        "fallback_by_window": window_stats,
        "fallback_full": full_stats,
    }
    return scored, diagnostics


def _score_binding(frame: pl.DataFrame) -> dict[str, Any]:
    ordered = frame.sort(["date", "symbol"])
    columns = ["core_score", *(_constants()["score_fields"].values())]
    out: dict[str, Any] = {}
    for column in columns:
        if column not in ordered.columns:
            raise RuntimeError(f"R641 score binding missing column: {column}")
        series = ordered[column]
        out[column] = {
            "rows": ordered.height,
            "non_null": int(series.is_not_null().sum()),
            "null": int(series.is_null().sum()),
            "sha256": _series_digest(series),
        }
    return out


def _load_r641_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    base = _r630()._load_fixed_panel_and_prepared(root)
    universe = base["universe"]
    combined_partial, diagnostics = _build_partial_neutral_scores(
        root,
        list(universe["selected_symbols"]),
        base["panel"],
        base["candidate_panel"],
    )
    constants = _constants()
    control_field = constants["score_fields"][constants["control_lambda"]]
    reference_field = constants["score_fields"][constants["reference_lambda"]]
    combined = (
        base["panel"]
        .join(combined_partial, on=["symbol", "date"], how="left", validate="1:1")
        .sort(["date", "symbol"])
    )
    if combined.height != base["panel"].height:
        raise RuntimeError("R641 combined panel changed row count")
    if combined.select(["symbol", "date"]).is_duplicated().any():
        raise RuntimeError("R641 combined panel has duplicate symbol/date")
    joined_check = base["panel"].select(["symbol", "date", "core_score"]).join(
        combined.select(["symbol", "date", control_field]),
        on=["symbol", "date"],
        how="inner",
        validate="1:1",
    )
    if joined_check.height != base["panel"].height:
        raise RuntimeError("R641 lambda=0 join row count mismatch")
    max_lambda0_diff = float(
        (joined_check["core_score"] - joined_check[control_field]).abs().max() or 0.0
    )
    if max_lambda0_diff != 0.0:
        raise RuntimeError(
            f"R641 lambda=0 score differs from R630 core_score: {max_lambda0_diff}"
        )
    diagnostics["lambda_0_max_abs_diff_vs_r630_core_score"] = max_lambda0_diff

    score_binding = _score_binding(combined)
    r639_result = json.loads(_paths()["r639_result"].read_text(encoding="utf-8"))
    r639_scores = r639_result["metrics"]["score_binding"]
    expected_control = r639_scores["core_score"]
    expected_reference = r639_scores["r639_static13_industry_neutral_score"]
    actual_control = score_binding[control_field]
    actual_reference = score_binding[reference_field]
    for field in ("rows", "non_null", "null", "sha256"):
        if actual_control[field] != expected_control[field]:
            raise RuntimeError(
                f"R641 lambda=0 score {field} != R630/R639: {actual_control[field]} != {expected_control[field]}"
            )
        if actual_reference[field] != expected_reference[field]:
            raise RuntimeError(
                f"R641 lambda=1 score {field} != R639: {actual_reference[field]} != {expected_reference[field]}"
            )
    diagnostics["score_identity"] = {
        "lambda_0_vs_r630_core_score": {
            "pass": True,
            "max_abs_diff": max_lambda0_diff,
            "expected_sha256": expected_control["sha256"],
            "actual_sha256": actual_control["sha256"],
        },
        "lambda_1_vs_r639_static13_industry_neutral": {
            "pass": True,
            "expected_sha256": expected_reference["sha256"],
            "actual_sha256": actual_reference["sha256"],
        },
    }

    prepared_partial: dict[str, Any] = {}
    fields = list(constants["score_fields"].values())
    for window, prepared in base["prepared_by_window"].items():
        extended = base["p5"]._extend_prepared_with_panel(prepared, combined, fields)
        preview = _r630()._prepared_preview(extended)
        if preview != base["prepared_matrix"][window]:
            raise RuntimeError(f"R641 extended prepared matrix changed: {window}")
        prepared_partial[window] = extended

    return {
        **base,
        "panel_combined": combined,
        "partial_scores": combined_partial,
        "partial_diagnostics": diagnostics,
        "prepared_partial_by_window": prepared_partial,
        "score_binding": score_binding,
    }


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    constants = _constants()
    for variant, window, costs in constants["run_matrix"]:
        for cost in costs:
            rows.append({"variant": variant, "window": window, "cost": cost})
    if len(rows) != constants["expected_run_count"]:
        raise RuntimeError("R641 run matrix count mismatch")
    return rows


def scientific_design() -> dict[str, Any]:
    constants = _constants()
    return {
        "research_id": constants["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": (
            "在 R630 固定当前 283 成分池上，把全池 rank 与 R639 行业内 rank "
            "按 λ 混合成部分行业中性化评分，能否找到一个 λ，使 validation "
            "beta 拖累下降的同时不过度清洗防御型行业的 alpha，从而让 "
            "validation 净超额相对 R630 static 改善？"
        ),
        "hypothesis": (
            "R639 完全行业中性化把 validation beta_excess 从 -0.4506 修到 "
            "-0.2059、beta 拖累占比从 73.5% 降到 33.5%，但 alpha_cum 从 "
            "-2.66pp 恶化到 -6.70pp，validation 年化超额反而略差。若防御型行业"
            "倾斜同时提供 beta 与 alpha，则中间 λ 可能以较小的 beta 改善换取"
            "较小的 alpha 损失，出现 validation 净超额改善的甜点；若 tradeoff "
            "曲线单调或所有 λ 均不改善，则部分中性化不能修复 validation。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in constants["windows"].items()
        },
        "coverage_window": {
            "start": str(constants["coverage_start"]),
            "end": str(constants["coverage_end"]),
        },
        "costs": {window: list(costs) for window, costs in constants["costs"].items()},
        "lambda_grid": list(constants["grid_lambdas"]),
        "control_lambda": constants["control_lambda"],
        "reference_lambda": constants["reference_lambda"],
        "all_lambdas": list(constants["all_lambdas"]),
        "variants": constants["variant_descriptions"],
        "primary_variants": list(constants["primary_variants"]),
        "control_variant": constants["control_variant"],
        "reference_variant": constants["reference_variant"],
        "mirror_primary_variant": constants["control_variant"],
        "mirror_control_variants": list(constants["primary_variants"]),
        "selection_protocol": {
            "selection_policy": "train_select_validation_confirm",
            "selection_window": "train",
            "selection_cost": "2x",
            "selection_metric": "excess_sharpe_desc",
            "tie_breaker": "excess_hs300_annual_desc",
            "final_tie_breaker": "grid_order_asc",
            "grid_lambdas": list(constants["grid_lambdas"]),
            "control_lambda_not_in_selection": True,
            "reference_lambda_not_in_selection": True,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_filter_used_for_selection": False,
        },
        "partial_industry_neutralization": {
            "method": "per_factor_daily_blend_full_pool_and_within_industry_rank_percentile",
            "formula": "(1-lambda) * full_pool_rank_percentile + lambda * industry_rank_percentile",
            "rank_formula": "(rank_average - 1) / max(n_non_null - 1, 1), clip [0,1], direction-adjusted",
            "aggregation": "mean_horizontal across 13 factor blended ranks ×100",
            "min_industry_bucket": constants["industry_min_bucket"],
            "fallback": "industry_count < 5 or industry_l1 null -> full-pool rank percentile",
            "industry_source": "r526_unified_pit_bundle_window/industry_history.parquet as-of",
            "industry_sha256": constants["expected_industry_sha256"],
            "industry_cap_retained": 3,
            "industry_cap_note": "industry_cap=3 是持仓行业上限，与评分行业中性化正交，保留不变",
        },
        "statistics": {
            "incremental_series": "daily lambda grid point 2x return minus lambda=0 static13_control 2x return, aligned by date",
            "newey_west_lag": constants["nw_lag"],
            "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_3_grid_lambdas",
            "bh_q_max_reported": constants["bh_q_max"],
            "bootstrap_block": constants["bootstrap_block"],
            "bootstrap_paths": constants["bootstrap_paths"],
        },
        "run_matrix": _run_matrix_document(),
        "expected_run_count": constants["expected_run_count"],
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
                "reason": "R641 是纯历史固定当前成分池 diagnostic_simulation 的参数网格，不产生新策略声明或 GBM 压力结论。",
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
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _known_limits() -> list[str]:
    return [
        "R641 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
        "固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol/coverage/exclusion 三个 hash 任一变化即 fail-closed。",
        "λ∈{0.25,0.5,0.75} 是预注册参数搜索：train 2x excess Sharpe 降序选参，并列取 train annual excess 高者，再并列取 grid order 升序；validation 只确认，recent/full 只披露。",
        "λ=0 必须与 R630 static_equal 9 run 逐位一致；λ=1 必须与 R639 static13_industry_neutral 9 run 逐位一致；两个端点的 score sha256 分别对齐 R630 core_score 与 R639 行业中性 score。任一不一致即 fail-closed。",
        "部分行业中性化使用 r526 industry_history.parquet 的 as-of 行业分类（sha256 4f9fd44e...），是重建 proxy，不是严格发布时点 vintage；行业分类修订会让结果变化。",
        "行业内 rank 的 bucket 定义为行业内当日该因子非空有效标的数；<5 时回退全池 rank。该阈值在运行前写死，不做敏感性搜索；回退频率在结果中披露。",
        "13 核心因子方向、等权聚合、窗口、执行参数、成本轴与 14 条 gate 阈值全部冻结复用；R641 不调执行参数、不放宽任何 gate。",
        "BH-FDR 跨 3 个 grid λ 点，是 train 超额增量显著性的多重比较诊断，不是选参过滤条件；q<=0.20 只披露。",
        "select_standard_parameter 被真实调用作独立诊断；其选中值不替代冻结的 train-excess-Sharpe 主选择。",
        "Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。",
        "所有 45 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。",
        "3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。",
        "结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。",
    ]


def _gate_definitions() -> dict[str, Any]:
    source = dict(_r630().GATE_DEFINITIONS)
    renames = {
        "full_beats_static_control": "full_beats_static13_control",
        "recent_beats_static_control": "recent_beats_static13_control",
        "validation_beats_static_control": "validation_beats_static13_control",
    }
    return {renames.get(key, key): value for key, value in source.items()}


def _mirror_gate_definitions() -> dict[str, Any]:
    primary = _gate_definitions()
    mirror = dict(primary)
    for key in (
        "full_beats_static13_control",
        "recent_beats_static13_control",
        "validation_beats_static13_control",
    ):
        value = mirror.pop(key)
        mirror[key.replace("static13", "neutralized")] = value
    return mirror


def _stress_gate_key(gates: dict[str, Any]) -> str:
    candidates = [
        key
        for key, value in gates.items()
        if not isinstance(value, bool)
        and isinstance(value, (int, float))
        and abs(float(value) - 0.06) < 1e-12
    ]
    if len(candidates) != 1:
        raise RuntimeError(f"cannot resolve R641 stress gate key: {sorted(gates)}")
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
        {"check": stress_key, "prereg_keys": [stress_key], "kind": "stress", "threshold": 0.06, "operator": ">="},
        {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
        {"check": f"validation_beats_{control_label}_control", "prereg_keys": [f"validation_beats_{control_label}_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
        {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
    )


def _window_metric(metrics: dict[str, Any], window: str) -> float:
    if window == "full":
        return float(metrics["excess_hs300_annual"])
    if window == "recent":
        return float(metrics["excess_hs300_recent"])
    if window == "validation":
        return float(metrics["validation_excess_hs300_annual"])
    raise RuntimeError(f"unknown window: {window}")


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _evaluate_gate(
    runs: dict[str, dict[str, Any]],
    *,
    primary_label: str,
    primary_run_variant: str,
    control_label: str,
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    gate_defs: dict[str, Any],
    all_run_variants: tuple[str, ...],
) -> dict[str, Any]:
    constants = _constants()
    defensive = evaluate_gate_policy_excess(
        {"id": primary_label, "relative_metrics": primary_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": primary_label, "relative_metrics": primary_relative},
        capture_profile="symmetric",
    )
    stress_3x = _r554()._period_comparison(
        runs[f"{primary_run_variant}|full|3x"], hs300, equal_weight
    )
    stress_excess = _r630()._annualize(
        float(stress_3x["excess_hs300"]), int(stress_3x["returns_observations"])
    )
    formal = [
        runs[f"{primary_run_variant}|full|2x"]["formal_evidence"],
        runs[f"{primary_run_variant}|full|3x"]["formal_evidence"],
        runs[f"{primary_run_variant}|recent|2x"]["formal_evidence"],
        runs[f"{primary_run_variant}|validation|2x"]["formal_evidence"],
    ]
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for variant in all_run_variants
        for cost in constants["costs"]["full"]
        for row in [runs[f"{variant}|full|{cost}"]]
    )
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
        "formal_evidence_all_passed": all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal
        ),
        f"full_beats_{control_label}_control": full_primary > full_control,
        "full_excess_annual_min": full_primary >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        f"recent_beats_{control_label}_control": recent_primary > recent_control,
        "recent_excess_annual_positive": recent_primary > 0.0,
        _stress_gate_key(gate_defs): stress_excess >= 0.06,
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        f"validation_beats_{control_label}_control": validation_primary > validation_control,
        "validation_excess_noise_floor": validation_primary >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in _gate_table_specs(control_label, gate_defs):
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
                row["display"] = _fmt_value(value)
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
            }
            row["display"] = f"{primary:+.2%} vs {control:+.2%} (spread {spread:+.2%})"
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
    if len(table) != 14:
        raise RuntimeError("gate table row count mismatch")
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
        "primary_variant": primary_label,
        "primary_run_variant": primary_run_variant,
        "control_variant": control_label,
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


def _fmt_percent(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.2%}"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.4f}"


def _fmt_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{float(value):+.4f}"
    return str(value)


def _snapshot_binding(
    root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any]
) -> dict[str, Any]:
    return _r630()._snapshot_binding(root, universe, prepared_matrix)


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R641 preregistration already exists: {paths['prereg']}")
    constants = _constants()
    gates = _gate_definitions()
    mirror_gates = _mirror_gate_definitions()
    loaded = _load_r641_panel_and_prepared(root)
    universe = loaded["universe"]
    prepared = loaded["prepared_matrix"]
    diagnostics = loaded["partial_diagnostics"]
    score_binding = loaded["score_binding"]
    snapshot = _snapshot_binding(root, universe, prepared)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    industry_binding = _industry_binding()
    design = scientific_design()
    input_hashes: dict[str, str] = {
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
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        input_hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for window, item in prepared.items():
        input_hashes[f"prepared_matrix_{window}_close"] = item["close_sha256"]
        input_hashes[f"prepared_matrix_{window}_symbols"] = item["symbols_sha256"]
        input_hashes[f"prepared_matrix_{window}_dates"] = item["dates_sha256"]
        input_hashes[f"prepared_matrix_{window}_rows"] = str(item["rows"])
    for file_name in runtime_binding["files"]:
        safe = file_name.replace("/", "_").replace(".", "_")
        input_hashes[f"runtime_{safe}"] = runtime_binding["files"][file_name]
    for source, item in source_binding.items():
        for key, value in item.items():
            input_hashes[f"{source}_{key}"] = value
    for column, item in score_binding.items():
        input_hashes[f"score_{column}"] = item["sha256"]
    payload = {
        "schema_version": 1,
        "research_id": constants["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": constants["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
            "universe": universe,
            "gate_definitions": gates,
            "mirror_gate_definitions": mirror_gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": snapshot,
            "industry_binding": industry_binding,
            "partial_neutral_score_diagnostics": diagnostics,
            "score_binding": score_binding,
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared,
            },
            "runtime_code_binding": {
                **runtime_binding,
            },
            "source_artifact_binding": source_binding,
            "gate_evaluation_policy": {
                "copy_original_r578_r630_thresholds_verbatim": True,
                "threshold_changes": [],
                "primary": "train 选中的 grid λ variant 作为 primary，static13_control 为 control",
                "control": "static13_control（R630 static_equal 原样）",
                "mirror": "static13_control 作为 primary，选中 λ variant 作为 control；仅披露",
                "beats_checks": "primary minus control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "all_pass_research_gate_conclusion": "selected_lambda_passed_all_14_checks_diagnostic_only",
                "any_fail_conclusion": "rejected",
                "any_fail_research_gate_conclusion": "selected_lambda_rejected_on_fixed_current_universe",
                "gate_table_row_count": 14,
                "prereg_gate_key_count": len(gates),
                "gate_table_row_count_note": (
                    "max_exposure_pct 与 no_leverage 合并为一条 no_leverage_max_exposure 检查，"
                    "因此 15 个 gate 字段由 14 条 admission check 承载。"
                ),
            },
        },
        "sample": {
            "coverage": {
                "start": str(constants["coverage_start"]),
                "end": str(constants["coverage_end"]),
                "sessions": 725,
            },
            **{
                window: {
                    "start": str(constants["windows"][window][0]),
                    "end": str(constants["windows"][window][1]),
                    "load_start": prepared[window]["start"],
                    "load_end": prepared[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
            "pit_end": constants["pit_end"],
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
            "fixed pool = R630 current_members 300 ∩ train coverage >=95% (725 sessions) = 283 symbols; three fixed-pool hashes frozen",
            "kline full tree + four window trees + v3 tree + industry hash + prepared matrix four-window fingerprints + runtime code bundle bound before any return run",
            "R630/R637A/R639 runner+preregistration+result (+markdown) hashes bound",
            "lambda grid {0.25,0.5,0.75} and all 45 runs frozen; lambda=0 and lambda=1 are structural controls, not selection candidates",
            "lambda=0 must reproduce R630 static_equal 9/9; lambda=1 must reproduce R639 static13_industry_neutral 9/9",
            "partial neutral score = (1-lambda)*full-pool rank + lambda*within-industry rank, <5 falls back to full pool; formula fixed before run",
            "R578/R630 original 14 admission checks / 15 gate fields are copied verbatim; no threshold relaxation",
            "train selection uses only train 2x excess Sharpe desc, then train annual excess desc, then grid order asc; validation/recent/full never used for selection",
            "BH-FDR is computed across the 3 grid lambdas as a multiplicity diagnostic, never a selection filter",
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
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root)
    paths = _paths()
    constants = _constants()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != constants["research_id"] or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R641 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R641 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R641 prereg gate definitions changed")
    if prereg.parameters.get("mirror_gate_definitions") != _mirror_gate_definitions():
        raise RuntimeError("R641 prereg mirror gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R641 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R641 historical PIT claim must be false")
    if tuple(sorted(prereg.parameters.get("lambda_grid", []))) != tuple(
        sorted(constants["grid_lambdas"])
    ):
        raise RuntimeError("R641 lambda grid changed")
    if prereg.parameters.get("control_lambda") != constants["control_lambda"]:
        raise RuntimeError("R641 control lambda changed")
    if prereg.parameters.get("reference_lambda") != constants["reference_lambda"]:
        raise RuntimeError("R641 reference lambda changed")
    universe = _r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R641 fixed universe changed: {key}")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R641 current_members.json changed")
    if universe["summary"]["selected_count"] != constants["expected_fixed_symbols"]:
        raise RuntimeError("R641 fixed universe count changed")
    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": _tree_hash(paths["kline"]),
        "kline_daily_enriched_through_2026_11_05": _tree_hash(
            paths["kline"], None, constants["end"]
        ),
        "v3_timeseries": _tree_hash(paths["v3"]),
        "membership_sha256": sha256(paths["membership"]),
        "industry_sha256": sha256(paths["industry"]),
        "confirmed_pairs_sha256": _r578().confirmed_pair_hash(
            _r578().load_confirmed_pairs(root)
        ),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R641 input changed: {key}")
    if _matrix_generation() != snapshot["matrix_generation"]:
        raise RuntimeError("R641 matrix generation changed")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _tree_hash(
            paths["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R641 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R641 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R641 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R641 published source artifact bytes changed")
    industry_binding = _industry_binding()
    if industry_binding != prereg.parameters["industry_binding"]:
        raise RuntimeError("R641 industry binding changed")
    if (
        prereg.parameters["partial_industry_neutralization"]["min_industry_bucket"]
        != constants["industry_min_bucket"]
    ):
        raise RuntimeError("R641 industry min bucket changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "universe": universe,
        "snapshot_binding": snapshot,
        "runtime_code_binding": frozen_runtime,
        "source_artifact_binding": source_binding,
        "industry_binding": industry_binding,
    }
    if with_prepared:
        loaded = _load_r641_panel_and_prepared(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R641 prepared matrix binding mismatch")
        if (
            loaded["partial_diagnostics"]
            != prereg.parameters["partial_neutral_score_diagnostics"]
        ):
            raise RuntimeError("R641 partial neutral score diagnostics changed")
        if loaded["score_binding"] != prereg.parameters["score_binding"]:
            raise RuntimeError("R641 score binding changed")
        if (
            loaded["universe"]["selected_symbols_sha256"]
            != universe["selected_symbols_sha256"]
        ):
            raise RuntimeError("R641 fixed universe mismatch between builds")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    constants = _constants()
    diagnostics = binding["partial_diagnostics"]
    return {
        "research_id": constants["research_id"],
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": _gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "coverage_table_sha256": binding["universe"]["coverage_table_sha256"],
        "exclusion_table_sha256": binding["universe"]["exclusion_table_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "industry_binding": binding["industry_binding"],
        "partial_neutral_score_diagnostics": {
            "method": diagnostics["method"],
            "blend_formula": diagnostics["blend_formula"],
            "min_industry_bucket": diagnostics["min_industry_bucket"],
            "score_rows_all": diagnostics["score_rows_all"],
            "score_rows_full_period": diagnostics["score_rows_full_period"],
            "coverage_by_lambda": diagnostics["coverage_by_lambda"],
            "score_identity": diagnostics["score_identity"],
            "lambda_0_max_abs_diff_vs_r630_core_score": diagnostics[
                "lambda_0_max_abs_diff_vs_r630_core_score"
            ],
        },
        "score_binding": binding["score_binding"],
        "expected_run_count": constants["expected_run_count"],
        "run_matrix": _run_matrix_document(),
    }


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_r641_panel_and_prepared(root)
    universe = loaded["universe"]
    diagnostics = loaded["partial_diagnostics"]
    return {
        "research_id": _constants()["research_id"],
        "research_type": RESEARCH_TYPE,
        "universe_summary": universe["summary"],
        "selected_symbols_sha256": universe["selected_symbols_sha256"],
        "coverage_table_sha256": universe["coverage_table_sha256"],
        "exclusion_table_sha256": universe["exclusion_table_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_coverage": loaded["coverage"],
        "score_binding": loaded["score_binding"],
        "partial_neutral_score_diagnostics": diagnostics,
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "expected_run_count": _constants()["expected_run_count"],
        "run_matrix": _run_matrix_document(),
    }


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
    constants = _constants()
    result: dict[str, Any] = {}
    for window, costs in constants["costs"].items():
        result[window] = {
            cost: _public_run(runs[f"{variant}|{window}|{cost}"]) for cost in costs
        }
    return result


def _compare_run_variant(
    *,
    label: str,
    variant: str,
    actual_runs: dict[str, dict[str, Any]],
    expected_variant: dict[str, Any],
    actual_relative: dict[str, Any],
    expected_relative: dict[str, Any],
) -> dict[str, Any]:
    constants = _constants()
    rows: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for window, costs in constants["costs"].items():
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
                    "actual_stats": actual["stats"],
                    "expected_stats": expected["stats"],
                    "actual_trade_count": actual["trade_count"],
                    "expected_trade_count": expected["trade_count"],
                    "actual_excess_hs300_annual": actual["metrics"].get(
                        "excess_hs300_annual"
                    ),
                    "expected_excess_hs300_annual": expected["metrics"].get(
                        "excess_hs300_annual"
                    ),
                }
            )
    if len(rows) != 9:
        raise RuntimeError(f"{label} comparison row count != 9")
    relative_equal = actual_relative == expected_relative
    if not relative_equal:
        mismatches.append("relative_metrics")
    if mismatches:
        raise RuntimeError(f"{label} structural check failed: {mismatches}")
    return {
        "label": label,
        "pass": not mismatches,
        "compared_run_count": len(rows),
        "mismatches": mismatches,
        "relative_metrics_equal": relative_equal,
        "actual_relative": actual_relative,
        "expected_relative": expected_relative,
        "rows": rows,
    }


def _static_control_consistency(
    runs: dict[str, dict[str, Any]], actual_relative: dict[str, Any]
) -> dict[str, Any]:
    constants = _constants()
    r630_result = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    return _compare_run_variant(
        label="lambda_0_vs_r630_static_equal",
        variant=constants["control_variant"],
        actual_runs=runs,
        expected_variant=r630_result["metrics"]["variants"]["static_equal"],
        actual_relative=actual_relative,
        expected_relative=r630_result["metrics"]["control_relative_metrics"],
    )


def _reference_lambda_one_consistency(
    runs: dict[str, dict[str, Any]], actual_relative: dict[str, Any]
) -> dict[str, Any]:
    constants = _constants()
    r639_result = json.loads(_paths()["r639_result"].read_text(encoding="utf-8"))
    return _compare_run_variant(
        label="lambda_1_vs_r639_static13_industry_neutral",
        variant=constants["reference_variant"],
        actual_runs=runs,
        expected_variant=r639_result["metrics"]["variants"][
            "static13_industry_neutral"
        ],
        actual_relative=actual_relative,
        expected_relative=r639_result["metrics"]["relative_metrics"][
            "static13_industry_neutral"
        ],
    )


def _attach_bh_fdr(
    points: list[dict[str, Any]],
    raw_train_2x: dict[float, dict[str, Any]],
    baseline_raw: dict[str, Any],
) -> dict[str, Any]:
    constants = _constants()
    p_values: list[float] = []
    for point in points:
        lam = float(point["params"]["lambda"])
        stats = _r601()._nw_one_sided(
            _r601()._daily_delta(raw_train_2x[lam], baseline_raw)
        )
        point["p_value"] = stats["p_value"]
        point["nw_t"] = stats["nw_t"]
        point["mean_daily_delta"] = stats["mean_daily_delta"]
        point["n_dates"] = stats["n_dates"]
        point["bh_p_role"] = "incremental_vs_lambda_0_static13_control"
        if point["p_value"] is None:
            raise RuntimeError(f"R641 missing NW p-value for lambda={lam:g}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = round(float(q_value), 10) if q_value is not None else None
        if point["q_value"] is None:
            raise RuntimeError(f"R641 missing BH q-value for {point['parameter']}")
        point["bh_significant_q_le_0_20"] = float(point["q_value"]) <= constants[
            "bh_q_max"
        ]
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    return {
        "method": "newey_west_lag20_one_sided_positive_then_benjamini_hochberg",
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "baseline": "lambda=0 static13_control (R630 static_equal)",
        "newey_west_lag": constants["nw_lag"],
        "bh_q_max_reported": constants["bh_q_max"],
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "q_le_0_20": [
            point["parameter"]
            for point in points
            if point["bh_significant_q_le_0_20"]
        ],
    }


def _select_primary_lambda(points: list[dict[str, Any]]) -> dict[str, Any] | None:
    constants = _constants()
    candidates = [
        point
        for point in points
        if point["train"]["metrics"].get("excess_sharpe") is not None
        and point["train"]["metrics"].get("excess_hs300_annual") is not None
    ]
    if not candidates:
        return None
    order = {
        float(lam): index
        for index, lam in enumerate(constants["grid_lambdas"])
    }
    return max(
        candidates,
        key=lambda point: (
            float(point["train"]["metrics"]["excess_sharpe"]),
            float(point["train"]["metrics"]["excess_hs300_annual"]),
            -order[float(point["params"]["lambda"])],
        ),
    )


def _standard_parameter_mc_diagnostic(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the generic selector as an independently visible diagnostic."""
    constraints = {
        "min_train_annual": 0.0,
        "max_mdd": -0.20,
        "min_trades": 20,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {"lambda": 0.5},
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


def _beta_mechanism(
    runs: dict[str, dict[str, Any]], hs300: dict[str, float]
) -> dict[str, Any]:
    """Validation 日超额对 HS300 的 NW20 HAC 回归，复用 R637A 口径。"""
    r637a = _r637a()
    constants = _constants()
    out: dict[str, Any] = {}
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        run = runs[f"{variant}|validation|2x"]
        series = r637a._daily_series(
            run["curve"], constants["validation_start"], hs300
        )
        beta = r637a._hac_ols_beta(
            series["strategy"] - series["index"],
            series["index"],
            lag=20,
        )
        decomposition = r637a._beta_alpha_decomposition(series, beta)
        out[variant] = {
            "lambda": lam,
            "run_id": run["run_id"],
            "manifest_sha256": run["manifest_sha256"],
            "observations": beta.get("observations"),
            "beta_excess": beta.get("beta"),
            "beta_strategy": beta.get("beta_strategy"),
            "beta_newey_west_t": beta.get("beta_newey_west_t"),
            "beta_p_two_sided": beta.get("beta_p_two_sided"),
            "alpha_annualized": beta.get("alpha_annualized"),
            "alpha_p_two_sided": beta.get("alpha_p_two_sided"),
            "r_squared": beta.get("r_squared"),
            "decomposition": decomposition,
        }
    control = out[constants["control_variant"]]
    reference = json.loads(
        _paths()["r637a_result"].read_text(encoding="utf-8")
    )["metrics"]["windows"]["validation"]["static_equal"]["beta_regression"]
    for key, control_key in (
        ("beta", "beta_excess"),
        ("beta_strategy", "beta_strategy"),
        ("alpha_annualized", "alpha_annualized"),
        ("beta_newey_west_t", "beta_newey_west_t"),
    ):
        if abs(float(control[control_key]) - float(reference[key])) > 1e-8:
            raise RuntimeError(
                f"R641 beta control does not reproduce R637A: {control_key} {control[control_key]} != {reference[key]}"
            )
    r639_beta = json.loads(
        _paths()["r639_result"].read_text(encoding="utf-8")
    )["metrics"]["beta_mechanism"]["variants"]["static13_industry_neutral"]
    reference_one = out[constants["reference_variant"]]
    for key in (
        "beta_excess",
        "beta_strategy",
        "alpha_annualized",
        "beta_newey_west_t",
        "beta_p_two_sided",
        "alpha_p_two_sided",
        "r_squared",
    ):
        if abs(float(reference_one[key]) - float(r639_beta[key])) > 1e-8:
            raise RuntimeError(
                f"R641 lambda=1 beta does not reproduce R639: {key} {reference_one[key]} != {r639_beta[key]}"
            )
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        current = out[variant]
        current["beta_excess_change_vs_control"] = round(
            float(current["beta_excess"]) - float(control["beta_excess"]), 10
        )
        current["beta_strategy_change_vs_control"] = round(
            float(current["beta_strategy"]) - float(control["beta_strategy"]), 10
        )
        current["alpha_cum_change_vs_control"] = round(
            float(current["decomposition"]["alpha_cum"])
            - float(control["decomposition"]["alpha_cum"]),
            10,
        )
        current["beta_share_abs_change_vs_control"] = round(
            float(current["decomposition"]["beta_share_abs"])
            - float(control["decomposition"]["beta_share_abs"]),
            10,
        )
    return {
        "window": "validation",
        "method": "y_t = daily strategy excess vs HS300; y = alpha + beta_excess * x + eps; Bartlett Newey-West HAC lag=20; beta_strategy = beta_excess + 1",
        "variants": out,
        "r637a_static_equal_reference": reference,
        "r639_static13_industry_neutral_reference": r639_beta,
    }


def _industry_mechanism(runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Validation 行业结构披露，复用 R637A 的行业归因口径。"""
    r637a = _r637a()
    constants = _constants()
    validation_start = constants["validation_start"]
    control_curve = runs[f"{constants['control_variant']}|validation|2x"]["curve"]
    dates = [
        str(row["date"])[:10]
        for row in control_curve
        if str(row["date"])[:10] > str(validation_start)
    ]
    industry = pl.read_parquet(_paths()["industry"]).select(
        pl.col("symbol").cast(pl.String),
        pl.col("effective_date").cast(pl.Date),
        pl.col("industry_pit").cast(pl.String),
    ).sort(["symbol", "effective_date"])
    snap = pl.read_parquet(_paths()["membership"]).select(
        pl.col("query_date").cast(pl.Date), pl.col("symbol").cast(pl.String)
    )
    ths = r637a.load_industry_l1(_paths()["data"])
    code_name, _ = r637a._industry_code_name_map(industry, ths)
    all_symbols = sorted(
        set(snap["symbol"].unique().to_list())
        | {
            str(trade["symbol"])
            for lam in constants["all_lambdas"]
            for trade in runs[
                f"{constants['variant_ids'][lam]}|validation|2x"
            ]["trades"]
        }
    )
    prices = r637a._prices_for_dates(
        _paths()["root"], dates + ["2024-12-31"], all_symbols
    )
    tables: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        table = r637a._industry_table(
            variant,
            runs[f"{variant}|validation|2x"],
            industry,
            snap,
            prices,
            code_name,
            dates,
            "2024-12-31",
        )
        tables[variant] = table
        l1 = sum(abs(float(row["weight_diff"])) for row in table["rows"])
        targets: dict[str, Any] = {}
        for target_name in ("电子", "有色金属", "通信"):
            matches = [row for row in table["rows"] if row["industry"] == target_name]
            if matches:
                row = matches[0]
                targets[target_name] = {
                    "industry_code": row["industry_code"],
                    "portfolio_weight": row["portfolio_weight"],
                    "hs300_weight": row["hs300_weight"],
                    "weight_diff": row["weight_diff"],
                    "portfolio_contribution": row["portfolio_contribution"],
                    "hs300_contribution": row["hs300_contribution"],
                    "difference": row["difference"],
                    "trade_count": row["trade_count"],
                }
            else:
                targets[target_name] = None
        summary[variant] = {
            "lambda": lam,
            "l1_weight_distance": round(l1, 10),
            "industry_coverage": table["industry_coverage"],
            "portfolio_days_with_positions": table["portfolio_days_with_positions"],
            "target_industries": targets,
        }
    control = summary[constants["control_variant"]]
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        if variant == constants["control_variant"]:
            summary[variant]["l1_delta_vs_control"] = None
            summary[variant]["l1_improvement_vs_control"] = None
            continue
        summary[variant]["l1_delta_vs_control"] = round(
            summary[variant]["l1_weight_distance"] - control["l1_weight_distance"], 10
        )
        summary[variant]["l1_improvement_vs_control"] = round(
            control["l1_weight_distance"] - summary[variant]["l1_weight_distance"], 10
        )
        for target_name in ("电子", "有色金属", "通信"):
            current = summary[variant]["target_industries"].get(target_name)
            base = control["target_industries"].get(target_name)
            if current is not None and base is not None:
                current[f"weight_change_vs_control"] = round(
                    float(current["portfolio_weight"]) - float(base["portfolio_weight"]),
                    10,
                )
                current[f"weight_diff_change_vs_control"] = round(
                    float(current["weight_diff"]) - float(base["weight_diff"]), 10
                )
    r637a_reference = json.loads(
        _paths()["r637a_result"].read_text(encoding="utf-8")
    )["metrics"]["industry"]["static_equal"]
    reference_l1 = sum(
        abs(float(row["weight_diff"])) for row in r637a_reference["rows"]
    )
    if abs(reference_l1 - float(control["l1_weight_distance"])) > 1e-8:
        raise RuntimeError(
            f"R641 industry control L1 does not reproduce R637A: {reference_l1} != {control['l1_weight_distance']}"
        )
    r639_industry = json.loads(
        _paths()["r639_result"].read_text(encoding="utf-8")
    )["metrics"]["industry_mechanism"]["variants"]["static13_industry_neutral"]
    reference_one = summary[constants["reference_variant"]]
    if abs(
        float(reference_one["l1_weight_distance"])
        - float(r639_industry["l1_weight_distance"])
    ) > 1e-8:
        raise RuntimeError("R641 lambda=1 industry L1 does not reproduce R639")
    for target_name in ("电子", "有色金属", "通信"):
        current = reference_one["target_industries"].get(target_name)
        expected = r639_industry["target_industries"].get(target_name)
        if current is None or expected is None:
            raise RuntimeError(f"R641 lambda=1 target industry missing: {target_name}")
        for key in ("portfolio_weight", "hs300_weight", "weight_diff"):
            if abs(float(current[key]) - float(expected[key])) > 1e-8:
                raise RuntimeError(
                    f"R641 lambda=1 target {target_name}.{key} does not reproduce R639"
                )
    return {
        "validation_dates": len(dates),
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
        "industry_source_sha256": constants["expected_industry_sha256"],
        "variants": summary,
        "tables": tables,
        "r637a_static_equal_reference_l1": round(reference_l1, 10),
        "r639_static13_industry_neutral_reference": r639_industry,
    }


def _tradeoff_curve(
    relative: dict[str, dict[str, Any]],
    beta: dict[str, Any],
    industry: dict[str, Any],
) -> dict[str, Any]:
    constants = _constants()
    control_validation = float(
        relative[constants["control_variant"]]["validation_excess_hs300_annual"]
    )
    r639_validation = float(
        json.loads(_paths()["r639_result"].read_text(encoding="utf-8"))["metrics"][
            "relative_metrics"
        ]["static13_industry_neutral"]["validation_excess_hs300_annual"]
    )
    rows: list[dict[str, Any]] = []
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        rel = relative[variant]
        b = beta["variants"][variant]
        ind = industry["variants"][variant]
        decomposition = b["decomposition"]
        validation = float(rel["validation_excess_hs300_annual"])
        row = {
            "lambda": lam,
            "variant": variant,
            "validation_excess_hs300_annual": validation,
            "validation_delta_vs_static13_control": round(
                validation - control_validation, 10
            ),
            "validation_delta_vs_r639_industry_neutral": round(
                validation - r639_validation, 10
            ),
            "validation_net_excess_improved_vs_control": validation > control_validation,
            "full_excess_hs300_annual": rel["excess_hs300_annual"],
            "recent_excess_hs300_annual": rel["excess_hs300_recent"],
            "excess_sharpe": rel["excess_sharpe"],
            "beta_excess": b["beta_excess"],
            "alpha_annualized": b["alpha_annualized"],
            "alpha_cum": decomposition["alpha_cum"],
            "beta_cum": decomposition["beta_cum"],
            "beta_share_abs": decomposition["beta_share_abs"],
            "alpha_share_abs": decomposition["alpha_share_abs"],
            "l1_weight_distance": ind["l1_weight_distance"],
            "l1_improvement_vs_control": ind["l1_improvement_vs_control"],
            "target_industries": {
                name: (
                    {
                        "portfolio_weight": item["portfolio_weight"],
                        "hs300_weight": item["hs300_weight"],
                        "weight_diff": item["weight_diff"],
                    }
                    if item is not None
                    else None
                )
                for name, item in ind["target_industries"].items()
            },
        }
        rows.append(row)
    improved = [row["lambda"] for row in rows if row["validation_net_excess_improved_vs_control"]]
    grid_improved = [
        row["lambda"]
        for row in rows
        if row["lambda"] in constants["grid_lambdas"]
        and row["validation_net_excess_improved_vs_control"]
    ]
    return {
        "question": "是否存在 validation 净超额改善的 λ 区间？",
        "control_validation_excess_hs300_annual": control_validation,
        "r639_validation_excess_hs300_annual": r639_validation,
        "rows": rows,
        "improved_lambdas": improved,
        "grid_improved_lambdas": grid_improved,
        "answer": (
            f"grid 中 validation 净超额改善的 λ：{grid_improved}"
            if grid_improved
            else "grid 中没有任何 λ 的 validation 净超额优于 static13_control"
        ),
    }


def _comparison_context(
    variants: dict[str, Any], relative: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    constants = _constants()
    r630_result = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    r639_result = json.loads(_paths()["r639_result"].read_text(encoding="utf-8"))
    r630_variant = r630_result["metrics"]["variants"]["static_equal"]
    r639_variant = r639_result["metrics"]["variants"]["static13_industry_neutral"]
    rows: list[dict[str, Any]] = []
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        for window in ("full", "train", "validation", "recent"):
            actual = variants[variant][window]["2x"]["metrics"]
            control = r630_variant[window]["2x"]["metrics"]
            neutral = r639_variant[window]["2x"]["metrics"]
            actual_excess = actual.get("excess_hs300_annual")
            control_excess = control.get("excess_hs300_annual")
            neutral_excess = neutral.get("excess_hs300_annual")
            rows.append(
                {
                    "lambda": lam,
                    "variant": variant,
                    "window": window,
                    "cost": "2x",
                    "excess_hs300_annual": actual_excess,
                    "r630_static_equal_excess_hs300_annual": control_excess,
                    "r639_industry_neutral_excess_hs300_annual": neutral_excess,
                    "delta_vs_r630_static_equal": round(
                        float(actual_excess) - float(control_excess), 10
                    )
                    if actual_excess is not None and control_excess is not None
                    else None,
                    "delta_vs_r639_industry_neutral": round(
                        float(actual_excess) - float(neutral_excess), 10
                    )
                    if actual_excess is not None and neutral_excess is not None
                    else None,
                    "excess_sharpe": actual.get("excess_sharpe"),
                }
            )
    return {
        "cost": "2x",
        "rows": rows,
        "r630_static_equal_relative": r630_result["metrics"][
            "control_relative_metrics"
        ],
        "r639_industry_neutral_relative": r639_result["metrics"][
            "relative_metrics"
        ]["static13_industry_neutral"],
    }


def _publish_with_retry(
    *, result: ResearchResultEnvelope, markdown: str, attachments: list[tuple[str, bytes]]
) -> Any:
    """发布结果；并行研究写 ledger 时按 5-30s 退避最多 10 次。"""
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r641_partial_industry_neutral_grid_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R641: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    constants = _constants()
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_partial_by_window = binding["prepared_partial_by_window"]
    coverage = binding["coverage"]
    hs300 = _r554()._load_hs300_returns(service)
    equal_weight = _r554()._load_equal_weight_returns(candidate_panel)
    r630_result = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    r639_result = json.loads(_paths()["r639_result"].read_text(encoding="utf-8"))

    runs: dict[str, dict[str, Any]] = {}

    def register_run(variant: str, window: str, cost: str) -> dict[str, Any]:
        score_field = constants["score_fields"][
            next(lam for lam in constants["all_lambdas"] if constants["variant_ids"][lam] == variant)
        ]
        start, end = constants["windows"][window]
        label = f"r641_{variant}_{window}_{cost}"
        print(f"R641: running {label}", flush=True)
        run = _r578()._run_window(
            runtime_fixed,
            service,
            prepared_partial_by_window[window],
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
            raise RuntimeError(f"R641 manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R641 run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R641 run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = run["formal_evidence"]["run_id"]
        run["metrics"] = _r630()._run_metrics(run, hs300, equal_weight)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    # === 1. lambda=0 structural control: 9 runs, must match R630 static_equal ===
    control_variant = constants["control_variant"]
    for window, costs in constants["costs"].items():
        for cost in costs:
            register_run(control_variant, window, cost)
    if len(runs) != 9:
        raise RuntimeError(f"R641 lambda=0 control run count {len(runs)} != 9")
    control_relative = _relative_metrics_for_variant(
        control_variant, runs, hs300, equal_weight
    )
    static_check = _static_control_consistency(runs, control_relative)
    print("R641: lambda=0 matches R630 static_equal (9 runs)", flush=True)

    # === 2. three grid lambdas: 27 runs ===
    for lam in constants["grid_lambdas"]:
        variant = constants["variant_ids"][lam]
        for window, costs in constants["costs"].items():
            for cost in costs:
                register_run(variant, window, cost)
    if len(runs) != 36:
        raise RuntimeError(f"R641 grid run count {len(runs)} != 36")

    # === 3. lambda=1 structural reference: 9 runs, must match R639 ===
    reference_variant = constants["reference_variant"]
    for window, costs in constants["costs"].items():
        for cost in costs:
            register_run(reference_variant, window, cost)
    if len(runs) != constants["expected_run_count"]:
        raise RuntimeError(
            f"R641 run count {len(runs)} != {constants['expected_run_count']}"
        )
    relative: dict[str, dict[str, Any]] = {}
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        relative[variant] = _relative_metrics_for_variant(
            variant, runs, hs300, equal_weight
        )
    if relative[control_variant] != control_relative:
        raise RuntimeError("R641 control relative metrics changed between checks")
    reference_check = _reference_lambda_one_consistency(
        runs, relative[reference_variant]
    )
    print("R641: lambda=1 matches R639 static13_industry_neutral (9 runs)", flush=True)

    variants = {
        constants["variant_ids"][lam]: _variant_public(
            constants["variant_ids"][lam], runs
        )
        for lam in constants["all_lambdas"]
    }
    window_rows: list[dict[str, Any]] = []
    for lam in constants["all_lambdas"]:
        variant = constants["variant_ids"][lam]
        for window in ("full", "train", "validation", "recent"):
            for cost in constants["costs"][window]:
                row = variants[variant][window][cost]
                metrics = row["metrics"]
                stats = row["stats"]
                window_rows.append(
                    {
                        "lambda": lam,
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                        "annual_return": stats.get("annual_return"),
                        "total_return": stats.get("total_return"),
                        "sharpe": stats.get("sharpe"),
                        "max_drawdown": stats.get("max_drawdown"),
                        "avg_exposure": stats.get("avg_exposure"),
                        "trade_count": row["trade_count"],
                        "excess_hs300_annual": metrics["excess_hs300_annual"],
                        "excess_equal_weight_annual": metrics[
                            "excess_equal_weight_annual"
                        ],
                        "excess_sharpe": metrics["excess_sharpe"],
                        "downside_capture": metrics["downside_capture"],
                        "upside_capture": metrics["upside_capture"],
                        "returns_observations": metrics["returns_observations"],
                    }
                )
    if len(window_rows) != constants["expected_run_count"]:
        raise RuntimeError(
            f"R641 window comparison rows {len(window_rows)} != {constants['expected_run_count']}"
        )

    # === 4. Train-only selection points and BH-FDR ===
    points: list[dict[str, Any]] = []
    raw_train_2x: dict[float, dict[str, Any]] = {}
    for order, lam in enumerate(constants["grid_lambdas"]):
        variant = constants["variant_ids"][lam]
        raw_train_2x[lam] = runs[f"{variant}|train|2x"]
        points.append(
            {
                "parameter": f"lambda={lam:g}",
                "params": {"lambda": lam},
                "order": order,
                "train": _metric_row(runs[f"{variant}|train|2x"], "train", "2x"),
                "train_3x": _metric_row(runs[f"{variant}|train|3x"], "train", "3x"),
                "validation": _metric_row(
                    runs[f"{variant}|validation|2x"], "validation", "2x"
                ),
                "validation_3x": _metric_row(
                    runs[f"{variant}|validation|3x"], "validation", "3x"
                ),
                "full": {
                    cost: _metric_row(runs[f"{variant}|full|{cost}"], "full", cost)
                    for cost in constants["costs"]["full"]
                },
                "recent": {
                    cost: _metric_row(
                        runs[f"{variant}|recent|{cost}"], "recent", cost
                    )
                    for cost in constants["costs"]["recent"]
                },
            }
        )
    bh_fdr = _attach_bh_fdr(
        points,
        raw_train_2x,
        runs[f"{control_variant}|train|2x"],
    )
    selected_point = _select_primary_lambda(points)
    if selected_point is None:
        raise RuntimeError("R641 no primary lambda selected")
    selected_lambda = float(selected_point["params"]["lambda"])
    selected_variant = constants["variant_ids"][selected_lambda]
    selected_relative = relative[selected_variant]
    selected_rows = {
        window: {
            cost: _metric_row(runs[f"{selected_variant}|{window}|{cost}"], window, cost)
            for cost in constants["costs"][window]
        }
        for window in ("full", "train", "validation", "recent")
    }
    control_relative_published = r630_result["metrics"]["control_relative_metrics"]
    if control_relative != control_relative_published:
        raise RuntimeError("R641 lambda=0 relative metrics != R630 published control")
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
        "selected_lambda": selected_lambda,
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
                "train_excess_sharpe": point["train"]["metrics"]["excess_sharpe"],
                "train_annual_excess_hs300": point["train"]["metrics"][
                    "excess_hs300_annual"
                ],
                "train_annual_return": point["train"]["stats"]["annual_return"],
                "train_max_drawdown": point["train"]["stats"]["max_drawdown"],
                "train_trade_count": point["train"]["trade_count"],
                "validation_excess_hs300_annual": point["validation"]["metrics"][
                    "excess_hs300_annual"
                ],
                "full_excess_hs300_annual": point["full"]["2x"]["metrics"][
                    "excess_hs300_annual"
                ],
                "recent_excess_hs300": point["recent"]["2x"]["metrics"][
                    "excess_hs300_annual"
                ],
                "p_value": point.get("p_value"),
                "q_value": point.get("q_value"),
                "nw_t": point.get("nw_t"),
                "bh_significant_q_le_0_20": point.get(
                    "bh_significant_q_le_0_20"
                ),
                "bh_significant_p_le_0_05": point.get("bh_significant_p_le_0_05"),
            }
            for point in points
        ],
        "validation_confirmation": {
            "validation_excess_hs300_annual": selected_relative[
                "validation_excess_hs300_annual"
            ],
            "control_validation_excess_hs300_annual": control_relative_published[
                "validation_excess_hs300_annual"
            ],
            "validation_gate_passed": float(
                selected_relative["validation_excess_hs300_annual"]
            )
            >= -0.02,
            "net_excess_improved_vs_static13_control": float(
                selected_relative["validation_excess_hs300_annual"]
            )
            > float(control_relative_published["validation_excess_hs300_annual"]),
            "beats_r639_industry_neutral": float(
                selected_relative["validation_excess_hs300_annual"]
            )
            > float(
                r639_result["metrics"]["relative_metrics"][
                    "static13_industry_neutral"
                ]["validation_excess_hs300_annual"]
            ),
            "meets_minus_2pct_noise_floor": float(
                selected_relative["validation_excess_hs300_annual"]
            )
            >= -0.02,
        },
    }

    # === 5. 14-gate primary and mirror ===
    gate = _evaluate_gate(
        runs,
        primary_label=selected_variant,
        primary_run_variant=selected_variant,
        control_label="static13",
        primary_relative=selected_relative,
        control_relative=control_relative_published,
        hs300=hs300,
        equal_weight=equal_weight,
        gate_defs=_gate_definitions(),
        all_run_variants=tuple(constants["variant_ids"].values()),
    )
    mirror = _evaluate_gate(
        runs,
        primary_label="static13_control",
        primary_run_variant=control_variant,
        control_label="neutralized",
        primary_relative=control_relative_published,
        control_relative=selected_relative,
        hs300=hs300,
        equal_weight=equal_weight,
        gate_defs=_mirror_gate_definitions(),
        all_run_variants=tuple(constants["variant_ids"].values()),
    )
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    research_gate_conclusion = (
        "selected_lambda_passed_all_14_checks_diagnostic_only"
        if gate["pass"]
        else "selected_lambda_rejected_on_fixed_current_universe"
    )
    mirror_conclusion = (
        "static13_control_admitted_on_fixed_current_universe"
        if mirror["pass"]
        else "static13_control_rejected_on_fixed_current_universe"
    )

    # === 6. Bootstrap the selected candidate's real equity curves ===
    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": constants["bootstrap_block"],
        "bootstrap_paths": constants["bootstrap_paths"],
        "windows": {
            "train_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|train|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64101,
            ),
            "validation_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|validation|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64102,
            ),
            "full_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|full|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64103,
            ),
            "recent_2x": bootstrap_equity_curve(
                runs[f"{selected_variant}|recent|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64104,
            ),
        },
    }

    # === 7. Standard parameter MC diagnostic (real generic selector call) ===
    standard_parameter_mc_diagnostic = _standard_parameter_mc_diagnostic(points)

    # === 8. Standard validation receipt with real parameter artifacts ===
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r641_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": point["parameter"],
                    "train": {
                        "annual_return": point["train"]["stats"]["annual_return"],
                        "max_drawdown": point["train"]["stats"]["max_drawdown"],
                    },
                    "validation": (
                        {
                            "annual_return": point["validation"]["stats"][
                                "annual_return"
                            ]
                        }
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
            prefix="r641_partial_industry_neutral_grid_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }
    parameter_mc = {
        "status": "complete",
        "required": True,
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
                float(selected_relative["validation_excess_hs300_annual"]) >= -0.02
            ),
            "net_excess_improved_vs_static13_control": bool(
                float(selected_relative["validation_excess_hs300_annual"])
                > float(control_relative_published["validation_excess_hs300_annual"])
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
        raise RuntimeError(f"R641 standard validation failed: {checked['errors']}")

    # === 9. Mechanism disclosures: beta / industry / alpha-beta tradeoff ===
    beta_mechanism = _beta_mechanism(runs, hs300)
    industry_mechanism = _industry_mechanism(runs)
    tradeoff_curve = _tradeoff_curve(relative, beta_mechanism, industry_mechanism)
    comparison_context = _comparison_context(variants, relative)

    negative: list[str] = []
    if gate["failed"]:
        negative.extend(
            f"selected lambda={selected_lambda:g} rejected: {row['gate']}={row['display']} ({row['gap']})"
            for row in gate["failed_details"]
        )
    else:
        negative.append(
            f"selected lambda={selected_lambda:g}: all 14 primary checks passed (diagnostic only)"
        )
    negative.append(
        "lambda=0 matched R630 static_equal 9/9: " + str(static_check["pass"])
    )
    negative.append(
        "lambda=1 matched R639 static13_industry_neutral 9/9: "
        + str(reference_check["pass"])
    )
    negative.append(
        "validation net excess improved lambdas: "
        + str(tradeoff_curve["improved_lambdas"])
    )
    negative.append(
        "BH-FDR q<=0.20 lambdas: "
        + str(bh_fdr["q_le_0_20"])
    )

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for lam in constants["all_lambdas"]
        for cost in constants["costs"]["full"]
        for row in [runs[f"{constants['variant_ids'][lam]}|full|{cost}"]]
    )
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": universe,
        "coverage": coverage,
        "score_binding": binding["score_binding"],
        "partial_neutral_score_diagnostics": binding["partial_diagnostics"],
        "industry_binding": binding["industry_binding"],
        "variants": variants,
        "relative_metrics": relative,
        "control_relative_metrics": control_relative_published,
        "gate": gate,
        "mirror_gate": mirror,
        "structural_checks": {
            "lambda_0_vs_r630_static_equal": static_check,
            "lambda_1_vs_r639_static13_industry_neutral": reference_check,
            "score_identity": binding["partial_diagnostics"]["score_identity"],
        },
        "selection": selection,
        "bh_fdr": bh_fdr,
        "standard_parameter_mc_diagnostic": standard_parameter_mc_diagnostic,
        "alpha_beta_tradeoff": tradeoff_curve,
        "comparison_vs_r630_r639": comparison_context,
        "window_comparison": window_rows,
        "beta_mechanism": beta_mechanism,
        "industry_mechanism": industry_mechanism,
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "standard_validation": standard_validation,
        "run_count": len(runs),
        "run_matrix": _run_matrix_document(),
        "run_manifests": [
            {
                "lambda": lam,
                "variant": constants["variant_ids"][lam],
                "window": window,
                "cost": cost,
                "run_id": runs[f"{constants['variant_ids'][lam]}|{window}|{cost}"][
                    "run_id"
                ],
                "manifest_path": runs[
                    f"{constants['variant_ids'][lam]}|{window}|{cost}"
                ]["manifest_path"],
                "manifest_sha256": runs[
                    f"{constants['variant_ids'][lam]}|{window}|{cost}"
                ]["manifest_sha256"],
            }
            for lam in constants["all_lambdas"]
            for window in ("full", "train", "validation", "recent")
            for cost in constants["costs"][window]
        ],
        "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
    }
    gate_results: dict[str, Any] = {
        "primary_variant": selected_variant,
        "selected_lambda": selected_lambda,
        "control_variant": "static13_control",
        "overall_pass": gate["pass"],
        "research_gate_conclusion": research_gate_conclusion,
        "primary": gate,
        "mirror": {
            **mirror,
            "research_gate_conclusion": mirror_conclusion,
        },
        "structural_checks": {
            "lambda_0_vs_r630_static_equal": {
                "pass": static_check["pass"],
                "compared_run_count": static_check["compared_run_count"],
                "mismatches": static_check["mismatches"],
            },
            "lambda_1_vs_r639_static13_industry_neutral": {
                "pass": reference_check["pass"],
                "compared_run_count": reference_check["compared_run_count"],
                "mismatches": reference_check["mismatches"],
            },
        },
        "gate_definitions": _gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
    }
    payload_for_md = {
        "research_id": constants["research_id"],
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
            "research_id": constants["research_id"],
            "research_type": RESEARCH_TYPE,
            "runner": constants["runner"],
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(_paths()["r630_result"]),
                sha256(_paths()["r637a_result"]),
                sha256(_paths()["r639_result"]),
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
        attachments=list(attachment_bytes.items()),
    )
    return {
        **result.model_dump(mode="json"),
        "published": published.__dict__,
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": runs,
    }


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gate = payload["gate_results"]
    constants = _constants()
    universe = metrics["universe"]
    summary = universe["summary"]
    selection = metrics["selection"]
    tradeoff = metrics["alpha_beta_tradeoff"]
    structural = metrics["structural_checks"]
    selected_lambda = float(selection["selected_lambda"])
    selected_variant = selection["selected_variant"]
    selected_relative = metrics["relative_metrics"][selected_variant]
    control_relative = metrics["control_relative_metrics"]
    lines: list[str] = [
        "# R641 — 部分行业中性化强度网格（alpha-beta 权衡曲线）",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；research_gate_conclusion=`{payload['research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 固定池：当前 {summary['current_member_count']} 只 → 有 kline 行 {summary['any_kline_count']} 只 → 覆盖 ≥95% 入选 {summary['selected_count']} 只；剔除 {summary['excluded_count']} 只。",
        f"- 结构校验：λ=0 对 R630 static_equal `{structural['lambda_0_vs_r630_static_equal']['pass']}`（{structural['lambda_0_vs_r630_static_equal']['compared_run_count']} run）；λ=1 对 R639 static13_industry_neutral `{structural['lambda_1_vs_r639_static13_industry_neutral']['pass']}`（{structural['lambda_1_vs_r639_static13_industry_neutral']['compared_run_count']} run）。",
        f"- score 结构校验：λ=0 vs R630 core_score sha256=`{structural['score_identity']['lambda_0_vs_r630_core_score']['actual_sha256']}`；λ=1 vs R639 行业中性 score sha256=`{structural['score_identity']['lambda_1_vs_r639_static13_industry_neutral']['actual_sha256']}`。",
        f"- train 选中 λ=`{selected_lambda:g}`（{selection['selected_parameter']}）：train 2x excess Sharpe `{selection['selected']['train']['metrics']['excess_sharpe']:+.4f}`，train annual excess `{selection['selected']['train']['metrics']['excess_hs300_annual']:+.2%}`。",
        f"- selected λ 14 gate：{sum(1 for v in gate['primary']['checks'].values() if v)} 通过 / {len(gate['primary']['failed'])} 失败；失败条目：" + (", ".join(f"`{x}`" for x in gate['primary']['failed']) if gate['primary']['failed'] else "无") + "。",
        f"- selected λ validation 2x 年化超额 `{selected_relative['validation_excess_hs300_annual']:+.2%}` vs static13_control `{control_relative['validation_excess_hs300_annual']:+.2%}`，净超额改善 `{selected_relative['validation_excess_hs300_annual'] - control_relative['validation_excess_hs300_annual']:+.2%}`；vs R639 行业中性 `{selected_relative['validation_excess_hs300_annual'] - metrics['comparison_vs_r630_r639']['r639_industry_neutral_relative']['validation_excess_hs300_annual']:+.2%}`。",
        f"- alpha-beta 权衡曲线：{tradeoff['answer']}",
        "",
        "## 冻结口径",
        "",
        f"- λ 网格：{list(constants['grid_lambdas'])}；λ=0 为 R630 static_equal 结构对照，λ=1 为 R639 static13_industry_neutral 结构对照；3 λ × 9 run + 18 对照 = 45 run。",
        f"- 固定池 symbols `{universe['selected_symbols_sha256']}`；coverage table `{universe['coverage_table_sha256']}`；exclusion table `{universe['exclusion_table_sha256']}`。",
        f"- prepared matrix：full dates={metrics['prepared_matrix_binding']['full']['dates']}，train={metrics['prepared_matrix_binding']['train']['dates']}，validation={metrics['prepared_matrix_binding']['validation']['dates']}，recent={metrics['prepared_matrix_binding']['recent']['dates']}。",
        f"- industry_history sha256 `{metrics['industry_binding']['sha256']}`；行业 bucket <{constants['industry_min_bucket']} 回退全池。",
        "",
        "## 方法",
        "",
        "- 每个因子逐日计算方向调整后的全池 rank percentile 与行业内 rank percentile；",
        "- 混合：`(1-λ) × 全池 rank + λ × 行业内 rank`；行业内有效标的数 <5 或行业为空时回退全池 rank；",
        "- 13 因子混合 rank 等权 `mean_horizontal ×100`；λ=0/1 必须分别复刻 R630/R639 的 score 与 9 run。",
        f"- score 覆盖（全区间）：" + ", ".join(
            f"λ={row['lambda']:g}: {row['full_period_non_null']}/{row['full_period_rows']}"
            for row in metrics["partial_neutral_score_diagnostics"]["coverage_by_lambda"].values()
        ) + "。",
        "",
        "## 结构校验（端点逐位一致）",
        "",
        "| 端点 | 参照 | compared runs | pass | mismatches | score sha256 |",
        "| --- | --- | ---: | --- | --- | --- |",
        f"| λ=0 | R630 static_equal | 9 | {structural['lambda_0_vs_r630_static_equal']['pass']} | {structural['lambda_0_vs_r630_static_equal']['mismatches']} | `{structural['score_identity']['lambda_0_vs_r630_core_score']['actual_sha256']}` |",
        f"| λ=1 | R639 static13_industry_neutral | 9 | {structural['lambda_1_vs_r639_static13_industry_neutral']['pass']} | {structural['lambda_1_vs_r639_static13_industry_neutral']['mismatches']} | `{structural['score_identity']['lambda_1_vs_r639_static13_industry_neutral']['actual_sha256']}` |",
        "",
        "## train 选 λ 与 BH-FDR",
        "",
        "| parameter | train excess Sharpe | train annual excess | validation annual excess | full 2x annual excess | recent 2x annual excess | NW p | BH q | q<=0.20 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for point in selection["points"]:
        lines.append(
            f"| {point['parameter']} | {_fmt_num(point['train_excess_sharpe'])} | {_fmt_percent(point['train_annual_excess_hs300'])} | {_fmt_percent(point['validation_excess_hs300_annual'])} | {_fmt_percent(point['full_excess_hs300_annual'])} | {_fmt_percent(point['recent_excess_hs300'])} | {_fmt_num(point['p_value'],)} | {_fmt_num(point['q_value'],)} | {point['bh_significant_q_le_0_20']} |"
        )
    lines += [
        f"- 选择规则：train 2x `excess_sharpe` 降序；并列取 train `excess_hs300_annual` 高者；再并列取 grid order 升序。最终选择 `{selection['selected_parameter']}`。",
        f"- BH-FDR family size=`{metrics['bh_fdr']['family_size']}`，方法 `{metrics['bh_fdr']['method']}`，q<=0.20 的 λ：`{metrics['bh_fdr']['q_le_0_20']}`。BH-FDR 只作诊断，不作选参过滤。",
        f"- 真调 `select_standard_parameter` 的诊断选中值：`{metrics['standard_parameter_mc_diagnostic']['selected']['parameter'] if metrics['standard_parameter_mc_diagnostic']['selected'] else None}`；该诊断不替代冻结的 train-excess-Sharpe 主选择。",
        "",
        "## alpha-beta 权衡曲线（validation，2x，NW20）",
        "",
        "| λ | validation excess | Δ vs static13_control | beta_excess | alpha_cum | beta share | L1 weight distance | 电子 Wp | 有色 Wp | 通信 Wp |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in tradeoff["rows"]:
        targets = row["target_industries"]
        def target_weight(name: str) -> str:
            item = targets.get(name)
            return _fmt_percent(item["portfolio_weight"]) if item is not None else "null"
        lines.append(
            f"| {row['lambda']:g} | {_fmt_percent(row['validation_excess_hs300_annual'])} | {_fmt_percent(row['validation_delta_vs_static13_control'])} | {_fmt_num(row['beta_excess'])} | {_fmt_percent(row['alpha_cum'])} | {_fmt_percent(row['beta_share_abs'])} | {_fmt_num(row['l1_weight_distance'])} | {target_weight('电子')} | {target_weight('有色金属')} | {target_weight('通信')} |"
        )
    lines += [
        "",
        f"- 回答：{tradeoff['answer']}。",
        f"- static13_control validation excess = {_fmt_percent(tradeoff['control_validation_excess_hs300_annual'])}；R639 industry neutral validation excess = {_fmt_percent(tradeoff['r639_validation_excess_hs300_annual'])}。",
        "",
        f"## Gate 判定（selected λ={selected_lambda:g}，primary 14 条）",
        "",
        f"结论：`{'PASS' if gate['primary']['pass'] else 'FAIL'}`；失败：{', '.join(gate['primary']['failed']) if gate['primary']['failed'] else '无'}。",
        "",
        "| check | value | threshold | pass | gap |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for row in gate["primary"]["table"]:
        lines.append(
            f"| {row['check']} | {row['display']} | {row['threshold']} | {row['pass']} | {row['gap']} |"
        )
    lines += [
        "",
        "### Mirror（static13_control 作 primary，selected λ 作 control；仅披露）",
        "",
        f"- pass=`{gate['mirror']['pass']}`；失败：{', '.join(gate['mirror']['failed']) if gate['mirror']['failed'] else '无'}；research_gate_conclusion=`{gate['mirror']['research_gate_conclusion']}`。",
        "",
        "## 3 λ × 窗口 × 成本（27 run）",
        "",
        "| λ | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_sharpe | trades |",
        "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["window_comparison"]:
        if row["lambda"] not in constants["grid_lambdas"]:
            continue
        lines.append(
            f"| {row['lambda']:g} | {row['window']} | {row['cost']} | {_fmt_percent(row['total_return'])} | {_fmt_percent(row['annual_return'])} | {_fmt_num(row['sharpe'])} | {_fmt_percent(row['max_drawdown'])} | {_fmt_percent(row['excess_hs300_annual'])} | {_fmt_num(row['excess_sharpe'])} | {row['trade_count']} |"
        )
    lines += [
        "",
        "## 与 R630 static_equal / R639 行业中性对照（2x）",
        "",
        "| λ | window | actual excess | R630 static excess | Δ vs R630 | R639 neutral excess | Δ vs R639 |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["comparison_vs_r630_r639"]["rows"]:
        lines.append(
            f"| {row['lambda']:g} | {row['window']} | {_fmt_percent(row['excess_hs300_annual'])} | {_fmt_percent(row['r630_static_equal_excess_hs300_annual'])} | {_fmt_percent(row['delta_vs_r630_static_equal'])} | {_fmt_percent(row['r639_industry_neutral_excess_hs300_annual'])} | {_fmt_percent(row['delta_vs_r639_industry_neutral'])} |"
        )
    lines += [
        "",
        "## 标准验证（parameter MC）",
        "",
        f"- `standard_validation.parameter_mc.status`=`{metrics['standard_validation']['parameter_mc']['status']}`；grid_size=`{metrics['standard_validation']['parameter_mc']['grid_size']}`。",
        f"- selection_policy=`{metrics['standard_validation']['parameter_mc']['selection_policy']}`；recent_used_for_selection=`{metrics['standard_validation']['parameter_mc']['recent_used_for_selection']}`。",
        f"- bootstrap：method=`{metrics['standard_validation']['parameter_mc']['bootstrap']['method']}`，block_size=`{metrics['standard_validation']['parameter_mc']['bootstrap']['block_size']}`，paths=`{metrics['standard_validation']['parameter_mc']['bootstrap']['bootstrap_paths']}`。",
        f"- artifacts：{', '.join(item['kind'] for item in metrics['standard_validation']['parameter_mc']['artifacts'])}。",
        "",
        "## 回测 run manifest",
        "",
        "| λ | window | cost | run_id | manifest_sha256 |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for row in metrics["run_manifests"]:
        lines.append(
            f"| {row['lambda']:g} | {row['window']} | {row['cost']} | {row['run_id']} | {row['manifest_sha256']} |"
        )
    lines += [
        "",
        "## 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += [
        "",
        "## 负知识",
        "",
    ]
    lines.extend(f"- {item}" for item in payload.get("negative_knowledge", []))
    lines.append("")
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": _constants()["research_id"],
        "round": _constants()["research_id"],
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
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
                    "preregistration": path.relative_to(ROOT).as_posix(),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                },
                ensure_ascii=False,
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
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R641 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:  # fail closed and retain evidence
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R641 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": _constants()["research_id"],
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"][
                    "research_gate_conclusion"
                ],
                "selected_lambda": payload["gate_results"]["selected_lambda"],
                "selected_variant": payload["gate_results"]["primary_variant"],
                "failed_gates": payload["gate_results"]["primary"]["failed"],
                "structural_checks": payload["gate_results"]["structural_checks"],
                "relative_metrics": {
                    lam: {
                        key: payload["metrics"]["relative_metrics"][
                            _constants()["variant_ids"][lam]
                        ][key]
                        for key in (
                            "excess_hs300_annual",
                            "excess_hs300_recent",
                            "validation_excess_hs300_annual",
                            "excess_sharpe",
                            "downside_capture",
                            "upside_capture",
                        )
                    }
                    for lam in _constants()["all_lambdas"]
                },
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
