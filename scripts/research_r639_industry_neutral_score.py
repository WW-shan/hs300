#!/usr/bin/env python3
"""R639: 行业中性化评分（修复行业配置 beta 拖累）。

纯历史 diagnostic_simulation。复用 R630 的固定 283 只当前成分池、四窗口
prepared matrix、执行参数、manifest/证据绑定和 R578 正式回测 helper；把
R630 static_equal 的 13 因子全池 rank percentile 改为逐日行业内 rank
percentile（行业内有效标的数 <5 时回退全池 rank），并做 13 因子与
13+uf_ep_roe_pb 两个中性化 variant 的逐 variant 14-gate 判定。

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
import time
import traceback
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest.evidence import runtime_version  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.research.gate_policy_excess import evaluate_gate_policy_excess  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r639_industry_neutral_score_preregistration.json"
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
        "result": research / "r639_industry_neutral_score_result.json",
        "markdown": research / "r639_industry_neutral_score_result.md",
        "attempt": research / "r639_attempt1_failure.json",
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
        "r635_prereg": research / "r635_core_extension_portfolio_preregistration.json",
        "r635_result": research / "r635_core_extension_portfolio_result.json",
        "r635_markdown": research / "r635_core_extension_portfolio_result.md",
        "r635_runner": ROOT / "scripts" / "research_r635_core_extension_portfolio.py",
        "r637a_prereg": research / "r637a_validation_failure_attribution_preregistration.json",
        "r637a_result": research / "r637a_validation_failure_attribution_result.json",
        "r637a_markdown": research / "r637a_validation_failure_attribution_result.md",
        "r637a_runner": ROOT / "scripts" / "research_r637a_validation_failure_attribution.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": ROOT / "scripts" / "research_r632b_untested_factor_screen.py",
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
    variants = (
        "static13_control",
        "static13_industry_neutral",
        "static13_industry_neutral_ep",
    )
    run_matrix = tuple(
        (variant, window, costs[window]) for variant in variants for window in ("full", "train", "validation", "recent")
    )
    return {
        "research_id": "R639",
        "runner": "scripts/research_r639_industry_neutral_score.py",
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
        "variants": variants,
        "primary_variants": ("static13_industry_neutral", "static13_industry_neutral_ep"),
        "control_variant": "static13_control",
        "run_matrix": run_matrix,
        "expected_run_count": 27,
        "industry_min_bucket": 5,
        "expected_industry_sha256": "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f",
        "expected_ep_definition_fingerprint": "bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19",
        "expected_r632b_factor_bundle": "593f26e922b93eaee7b5a22e5c7544134e23520cde3cfa2f38e6b9a01059d535",
        "score_fields": {
            "static13_control": "core_score",
            "static13_industry_neutral": "r639_static13_industry_neutral_score",
            "static13_industry_neutral_ep": "r639_static13_industry_neutral_ep_score",
        },
        "variant_descriptions": {
            "static13_control": "R630 static_equal 原样：13 因子全池 rank percentile 等权 core_score",
            "static13_industry_neutral": "13 核心因子逐日行业内 rank percentile（方向调整后）等权 mean；行业内有效标的数 <5 回退全池 rank",
            "static13_industry_neutral_ep": "13 核心 + uf_ep_roe_pb（R632B 冻结 orientation_sign=+1，方向 high）；全部 14 因子均做行业内 rank",
        },
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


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
    return _load_module("research_r578_macro_gated_portfolio")


def _r554() -> Any:
    return _load_module("research_r554_industry_neutral_confirmation")


def _r542() -> Any:
    return _load_module("research_r542_recent_failure_attribution")


def _r545() -> Any:
    return _load_module("research_r545_stable7_risk_budget")


def _r632b() -> Any:
    return _load_module("research_r632b_untested_factor_screen")


def _r635() -> Any:
    return _load_module("research_r635_core_extension_portfolio")


def _r637a() -> Any:
    return _load_module("research_r637a_validation_failure_attribution")


def _tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    return _r630().tree_hash(root, start, end)


def _array_digest(array: Any) -> str:
    return _r630().array_digest(array)


def _text_list_sha256(items: list[str]) -> str:
    return _r630()._text_list_sha256(items)


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _series_digest(series: pl.Series) -> str:
    array = series.cast(pl.Float64).to_numpy()
    return _array_digest(array)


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
        "r635": (paths["r635_prereg"], paths["r635_result"], paths["r635_markdown"], paths["r635_runner"]),
        "r637a": (paths["r637a_prereg"], paths["r637a_result"], paths["r637a_markdown"], paths["r637a_runner"]),
        "r632b": (paths["r632b_prereg"], paths["r632b_result"], paths["r632b_markdown"], paths["r632b_runner"]),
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
        raise RuntimeError(f"R639 industry_history changed: {actual} != {expected}")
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


def _industry_rank_expr(
    column: str,
    direction: str,
    *,
    bucket_column: str = "_industry_bucket",
    min_bucket: int,
) -> pl.Expr:
    """逐日行业内 (rank-1)/(n-1) percentile；小行业回退到全池同口径 rank。

    与 R578/R630 static core_score 的 full-pool rank 公式保持一致：
    (rank_average - 1) / max(n_non_null - 1, 1)，clip [0,1]，方向调整；
    因子值为 null 或当日全池有效标的数 <30 时为 null（mean_horizontal 跳过 null）。
    """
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
    return (
        pl.when(pl.col(column).is_not_null() & (full_count >= 30))
        .then(
            pl.when(use_industry)
            .then(industry_directional)
            .otherwise(full_directional)
        )
        .otherwise(None)
        .cast(pl.Float64)
        .alias(f"_r639_neutral_rank_{column}")
    )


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


def _build_industry_neutral_scores(
    root: Path,
    fixed_symbols: list[str],
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """构造 13 因子与 13+EP 的行业内 rank percentile 等权分数。"""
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
            f"R639 industry neutral base row count changed: {base.height} != {candidate_panel.height}"
        )
    if base.select(["symbol", "date"]).is_duplicated().any():
        raise RuntimeError("R639 industry neutral base has duplicate symbol/date")
    base = base.with_columns(
        pl.coalesce([pl.col("industry_l1"), pl.lit("__UNKNOWN__")]).alias(
            "_industry_bucket"
        )
    )

    min_bucket = int(constants["industry_min_bucket"])
    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    rank_columns: list[str] = []
    expressions: list[pl.Expr] = []
    for factor_id in factor_ids:
        direction = str(r578.FACTOR_DIRECTIONS[factor_id])
        rank_columns.append(f"_r639_neutral_rank_{factor_id}")
        expressions.append(
            _industry_rank_expr(
                factor_id,
                direction,
                min_bucket=min_bucket,
            )
        )

    # EP 因子来自 R632B 的冻结 work panel；先绑定定义指纹再参与 rank。
    r635 = _r635()
    candidate_binding = r635._candidate_binding()
    ep_binding = candidate_binding["factors"]["uf_ep_roe_pb"]
    if (
        candidate_binding["factor_definition_bundle_sha256"]
        != constants["expected_r632b_factor_bundle"]
    ):
        raise RuntimeError("R639 R632B factor definition bundle changed")
    if ep_binding["custom_file_sha256"] != constants["expected_ep_definition_fingerprint"]:
        raise RuntimeError("R639 uf_ep_roe_pb definition fingerprint changed")
    if ep_binding["evaluation_direction"] != "high":
        raise RuntimeError("R639 uf_ep_roe_pb direction changed")
    r632 = _r632b()
    r632._ensure_runtime_registry()
    work, work_evidence = r632.build_work_panel(fixed_symbols, cutoff=constants["end"])
    if "uf_ep_roe_pb" not in work.columns:
        raise RuntimeError("R639 R632B work panel missing uf_ep_roe_pb")
    work_keys = work.select(["symbol", "date"]).unique()
    if work_keys.height != work.height:
        raise RuntimeError("R639 R632B work panel has duplicate symbol/date")
    base = base.join(
        work.select(["symbol", "date", "uf_ep_roe_pb"]),
        on=["symbol", "date"],
        how="left",
    )
    if base.height != candidate_panel.height:
        raise RuntimeError("R639 EP join changed row count")
    expressions.append(
        _industry_rank_expr("uf_ep_roe_pb", "high", min_bucket=min_bucket)
    )
    rank_columns.append("_r639_neutral_rank_uf_ep_roe_pb")
    base = base.with_columns(expressions)

    core_columns = [column for column in rank_columns if column != "_r639_neutral_rank_uf_ep_roe_pb"]
    score13 = pl.mean_horizontal([pl.col(column) for column in core_columns]) * 100.0
    score14 = pl.mean_horizontal([pl.col(column) for column in rank_columns]) * 100.0
    scored = base.with_columns(
        score13.cast(pl.Float64).alias("r639_static13_industry_neutral_score"),
        score14.cast(pl.Float64).alias("r639_static13_industry_neutral_ep_score"),
    ).select(
        "symbol",
        "date",
        "r639_static13_industry_neutral_score",
        "r639_static13_industry_neutral_ep_score",
    )

    window_stats: dict[str, Any] = {}
    for window, (start, end) in constants["windows"].items():
        window_frame = base.filter(
            (pl.col("date") >= pl.lit(start)) & (pl.col("date") <= pl.lit(end))
        )
        per_factor = {
            factor_id: _factor_fallback_stats(
                window_frame, factor_id, min_bucket=min_bucket
            )
            for factor_id in factor_ids
        }
        per_factor["uf_ep_roe_pb"] = _factor_fallback_stats(
            window_frame, "uf_ep_roe_pb", min_bucket=min_bucket
        )
        window_stats[window] = per_factor

    full_frame = base.filter(
        (pl.col("date") >= pl.lit(constants["start"]))
        & (pl.col("date") <= pl.lit(constants["end"]))
    )
    full_stats = {
        factor_id: _factor_fallback_stats(full_frame, factor_id, min_bucket=min_bucket)
        for factor_id in factor_ids
    }
    full_stats["uf_ep_roe_pb"] = _factor_fallback_stats(
        full_frame, "uf_ep_roe_pb", min_bucket=min_bucket
    )
    industry_null = int(base.select(pl.col("industry_l1").is_null().sum()).item())
    full_period_base = base.filter(
        (pl.col("date") >= pl.lit(constants["start"]))
        & (pl.col("date") <= pl.lit(constants["end"]))
    )
    full_period_scored = scored.filter(
        (pl.col("date") >= pl.lit(constants["start"]))
        & (pl.col("date") <= pl.lit(constants["end"]))
    )
    score13_non_null = int(full_period_scored.select(pl.col("r639_static13_industry_neutral_score").is_not_null().sum()).item())
    score14_non_null = int(full_period_scored.select(pl.col("r639_static13_industry_neutral_ep_score").is_not_null().sum()).item())
    ep_non_null = int(full_period_base.select(pl.col("uf_ep_roe_pb").is_not_null().sum()).item())
    diagnostics = {
        "method": (
            "13 个核心因子分别逐日行业内 (rank_average-1)/(n_non_null_in_industry-1) "
            "percentile，方向调整后等权 mean_horizontal ×100；行业内有效标的数 <5 "
            "回退全池同口径 rank percentile；null 语义与 R630 static core_score 一致"
        ),
        "min_industry_bucket": min_bucket,
        "bucket_size_definition": "行业内当日该因子非空有效标的数",
        "fallback_rule": (
            "industry_count < 5 或 industry_l1 为空 → 使用全池 rank percentile；"
            "全池有效标的数 <30 时仍为 null"
        ),
        "null_semantics": "mean_horizontal 跳过 null 因子 rank；所有因子均 null 的行分数为 null",
        "ep_factor": {
            **ep_binding,
            "non_null_rows_full": ep_non_null,
            "rows_full": full_period_base.height,
            "non_null_ratio_full": round(ep_non_null / full_period_base.height, 10)
            if full_period_base.height
            else None,
        },
        "industry_l1_null_symbol_days": industry_null,
        "industry_l1_null_ratio": round(industry_null / base.height, 10) if base.height else None,
        "score_rows": full_period_scored.height,
        "score13_non_null": score13_non_null,
        "score14_non_null": score14_non_null,
        "fallback_by_window": window_stats,
        "fallback_full": full_stats,
        "r632b_work_panel": {
            "rows": work.height,
            "columns": len(work.columns),
            "evidence_keys": sorted(work_evidence.keys()) if isinstance(work_evidence, dict) else None,
        },
    }
    return scored, diagnostics


def _score_binding(frame: pl.DataFrame) -> dict[str, Any]:
    ordered = frame.sort(["date", "symbol"])
    out: dict[str, Any] = {}
    for column in (
        "core_score",
        "r639_static13_industry_neutral_score",
        "r639_static13_industry_neutral_ep_score",
    ):
        if column not in ordered.columns:
            raise RuntimeError(f"R639 score binding missing column: {column}")
        series = ordered[column]
        out[column] = {
            "rows": ordered.height,
            "non_null": int(series.is_not_null().sum()),
            "null": int(series.is_null().sum()),
            "sha256": _series_digest(series),
        }
    return out


def _load_r639_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    base = _r630()._load_fixed_panel_and_prepared(root)
    universe = base["universe"]
    combined_neutral, diagnostics = _build_industry_neutral_scores(
        root,
        list(universe["selected_symbols"]),
        base["panel"],
        base["candidate_panel"],
    )
    combined = (
        base["panel"]
        .join(combined_neutral, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    if combined.height != base["panel"].height:
        raise RuntimeError("R639 combined panel changed row count")
    if combined.select(["symbol", "date"]).is_duplicated().any():
        raise RuntimeError("R639 combined panel has duplicate symbol/date")
    joined_check = base["panel"].select(["symbol", "date", "core_score"]).join(
        combined.select(["symbol", "date", "core_score"]),
        on=["symbol", "date"],
        how="inner",
        suffix="_combined",
    )
    if joined_check.height != base["panel"].height:
        raise RuntimeError("R639 core_score join row count mismatch")
    max_core_diff = float(
        (joined_check["core_score"] - joined_check["core_score_combined"]).abs().max() or 0.0
    )
    if max_core_diff != 0.0:
        raise RuntimeError(f"R639 core_score changed before run: {max_core_diff}")

    neutral_fields = [
        "r639_static13_industry_neutral_score",
        "r639_static13_industry_neutral_ep_score",
    ]
    prepared_neutral: dict[str, Any] = {}
    for window, prepared in base["prepared_by_window"].items():
        extended = base["p5"]._extend_prepared_with_panel(
            prepared, combined, neutral_fields
        )
        preview = _r630()._prepared_preview(extended)
        if preview != base["prepared_matrix"][window]:
            raise RuntimeError(f"R639 extended prepared matrix changed: {window}")
        prepared_neutral[window] = extended

    return {
        **base,
        "panel_combined": combined,
        "neutral_scores": combined_neutral,
        "neutral_diagnostics": diagnostics,
        "prepared_neutral_by_window": prepared_neutral,
        "score_binding": _score_binding(combined),
    }


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant, window, costs in _constants()["run_matrix"]:
        for cost in costs:
            rows.append({"variant": variant, "window": window, "cost": cost})
    if len(rows) != _constants()["expected_run_count"]:
        raise RuntimeError("R639 run matrix count mismatch")
    return rows


def scientific_design() -> dict[str, Any]:
    constants = _constants()
    return {
        "research_id": constants["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": (
            "在 R630 固定当前 283 成分池上，把 13 核心因子的逐日全池 rank percentile "
            "改为行业内 rank percentile（行业内有效标的数 <5 回退全池）后，"
            "组合行业分布是否更接近 HS300 等权行业分布、validation 的 beta 拖累是否缓解？"
            "加入 R635 冻结的 uf_ep_roe_pb（方向 high）做 14 因子行业中性版是否进一步改善？"
        ),
        "hypothesis": (
            "R637A 归因显示 static_equal validation 73.5% 的负超额来自防御型低 beta，"
            "电子/有色金属零配置是最大相对拖累。若行业中性化能让评分不再系统性偏向"
            "银行/公用事业/医药等低 beta 行业，则组合行业权重 L1 距离应下降、电子/有色"
            "配置上升、beta_excess 向 0 靠近，validation 负超额收窄；若行业结构不变或"
            "恶化，则行业中性化不能修复该 beta 拖累。"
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
        "variants": constants["variant_descriptions"],
        "primary_variants": list(constants["primary_variants"]),
        "control_variant": constants["control_variant"],
        "mirror_primary_variant": constants["control_variant"],
        "mirror_control_variants": list(constants["primary_variants"]),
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
        "industry_neutralization": {
            "method": "per_factor_within_industry_daily_rank_percentile",
            "rank_formula": "(rank_average - 1) / max(n_non_null - 1, 1), clip [0,1], direction-adjusted",
            "aggregation": "mean_horizontal across factor ranks ×100",
            "min_industry_bucket": constants["industry_min_bucket"],
            "fallback": "industry_count < 5 or industry_l1 null → full-pool rank percentile",
            "industry_source": "r526_unified_pit_bundle_window/industry_history.parquet as-of",
            "industry_sha256": constants["expected_industry_sha256"],
            "industry_cap_retained": 3,
            "industry_cap_note": "industry_cap=3 是持仓行业上限，与评分行业中性化正交，保留不变",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": "R639 是纯历史固定当前成分池 diagnostic_simulation，不产生新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "status": "not_applicable",
                "required": False,
                "reason": "无参数搜索；13 因子方向、EP 方向、行业内 rank 规则、<5 回退阈值、窗口与 14 条 gate 全部冻结。",
            },
            "artifacts": [],
        },
    }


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
        raise RuntimeError(f"cannot resolve R639 stress gate key: {sorted(gates)}")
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
    primary_variant: str,
    control_variant: str,
    control_label: str,
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    gate_defs: dict[str, Any],
    all_variants: tuple[str, ...],
) -> dict[str, Any]:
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
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for variant in all_variants
        for cost in _constants()["costs"]["full"]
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
                row["display"] = _r630()._fmt_value(value)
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
        raise RuntimeError("R639 gate table row count mismatch")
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
        "primary_variant": primary_variant,
        "control_variant": control_variant,
        "control_label": control_label,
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


def _snapshot_binding(
    root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any]
) -> dict[str, Any]:
    return _r630()._snapshot_binding(root, universe, prepared_matrix)


def _known_limits() -> list[str]:
    return [
        "R639 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
        "固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；任何 symbol/hash 变化即 fail-closed。",
        "行业中性化使用 r526 industry_history.parquet 的 as-of 行业分类（sha256 4f9fd44e...），是重建 proxy，不是严格发布时点 vintage；行业分类修订会让行业中性结果变化。",
        "行业内 rank 的 bucket 定义为行业内当日该因子非空有效标的数；<5 时回退全池 rank。该阈值在运行前写死，不做敏感性搜索；回退频率在结果中披露。",
        "行业中性化只改变评分横截面，不改变 industry_cap=3 的持仓行业上限；两个机制正交。",
        "13 核心因子方向、EP 定义与方向、等权聚合、窗口、成本轴与 14 条 gate 阈值全部冻结复用；R639 不调参、不搜索、不放宽任何阈值。",
        "Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。",
        "所有 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。",
        "3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。",
        "结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(f"R639 preregistration already exists: {paths['prereg']}")
    gates = _gate_definitions()
    mirror_gates = _mirror_gate_definitions()
    loaded = _load_r639_panel_and_prepared(root)
    universe = loaded["universe"]
    prepared = loaded["prepared_matrix"]
    diagnostics = loaded["neutral_diagnostics"]
    score_binding = loaded["score_binding"]
    snapshot = _snapshot_binding(root, universe, prepared)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    industry_binding = _industry_binding()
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
        "ep_definition_fingerprint": str(diagnostics["ep_factor"]["definition_fingerprint"]),
        "ep_custom_file_sha256": str(diagnostics["ep_factor"]["custom_file_sha256"]),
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
    for column, item in score_binding.items():
        input_hashes[f"score_{column}"] = item["sha256"]
    payload = {
        "schema_version": 1,
        "research_id": _constants()["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": _constants()["runner"],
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
            "industry_neutral_score_diagnostics": diagnostics,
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
                "primary": "各中性化 variant 分别作为 primary，static13_control 为共同 control",
                "control": "static13_control",
                "mirror": "static13_control 作为 primary，各中性化 variant 分别作为 control",
                "beats_checks": "primary minus control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "all_pass_research_gate_conclusion": "admitted_on_fixed_current_universe",
                "any_fail_conclusion": "rejected",
                "any_fail_research_gate_conclusion": "rejected_on_fixed_current_universe",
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
                "start": str(_constants()["coverage_start"]),
                "end": str(_constants()["coverage_end"]),
                "sessions": 725,
            },
            **{
                window: {
                    "start": str(_constants()["windows"][window][0]),
                    "end": str(_constants()["windows"][window][1]),
                    "load_start": prepared[window]["start"],
                    "load_end": prepared[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
            "pit_end": _constants()["pit_end"],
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
            "kline full tree + four window trees + v3 tree + industry hash + EP definition fingerprint + prepared matrix four-window fingerprints + runtime code bundle bound before any return run",
            "R630/R635/R637A runner+prereg+result+markdown hashes bound; R632B factor bundle bound",
            "two neutralized variants × four windows × 2x/3x plus full 5x = 27 runs; static13_control 9 runs must reproduce R630 static_equal bit-for-bit",
            "industry neutralization is per-factor daily within-industry rank percentile, min bucket <5 falls back to full-pool; threshold fixed before run",
            "R578/R630 original 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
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
    root = Path(root)
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != _constants()["research_id"] or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R639 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R639 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _gate_definitions():
        raise RuntimeError("R639 prereg gate definitions changed")
    if prereg.parameters.get("mirror_gate_definitions") != _mirror_gate_definitions():
        raise RuntimeError("R639 prereg mirror gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R639 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R639 historical PIT claim must be false")
    universe = _r630().build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R639 fixed universe changed: {key}")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R639 current_members.json changed")
    if universe["summary"]["selected_count"] != _constants()["expected_fixed_symbols"]:
        raise RuntimeError("R639 fixed universe count changed")
    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": _tree_hash(_paths()["kline"]),
        "kline_daily_enriched_through_2026_11_05": _tree_hash(
            _paths()["kline"], None, _constants()["end"]
        ),
        "v3_timeseries": _tree_hash(_paths()["v3"]),
        "membership_sha256": sha256(_paths()["membership"]),
        "industry_sha256": sha256(_paths()["industry"]),
        "confirmed_pairs_sha256": _r578().confirmed_pair_hash(
            _r578().load_confirmed_pairs(root)
        ),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R639 input changed: {key}")
    if _matrix_generation() != snapshot["matrix_generation"]:
        raise RuntimeError("R639 matrix generation changed")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = _tree_hash(
            _paths()["kline"],
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R639 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R639 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R639 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R639 published source artifact bytes changed")
    industry_binding = _industry_binding()
    if industry_binding != prereg.parameters["industry_binding"]:
        raise RuntimeError("R639 industry binding changed")
    if (
        prereg.parameters["industry_neutralization"]["min_industry_bucket"]
        != _constants()["industry_min_bucket"]
    ):
        raise RuntimeError("R639 industry min bucket changed")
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
        loaded = _load_r639_panel_and_prepared(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R639 prepared matrix binding mismatch")
        if loaded["neutral_diagnostics"] != prereg.parameters["industry_neutral_score_diagnostics"]:
            raise RuntimeError("R639 industry neutral score diagnostics changed")
        if loaded["score_binding"] != prereg.parameters["score_binding"]:
            raise RuntimeError("R639 score binding changed")
        if loaded["universe"]["selected_symbols_sha256"] != universe["selected_symbols_sha256"]:
            raise RuntimeError("R639 fixed universe mismatch between builds")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    constants = _constants()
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
        "industry_neutral_score_diagnostics": {
            "method": binding["neutral_diagnostics"]["method"],
            "min_industry_bucket": binding["neutral_diagnostics"]["min_industry_bucket"],
            "fallback_full": binding["neutral_diagnostics"]["fallback_full"],
            "score13_non_null": binding["neutral_diagnostics"]["score13_non_null"],
            "score14_non_null": binding["neutral_diagnostics"]["score14_non_null"],
        },
        "score_binding": binding["score_binding"],
        "expected_run_count": constants["expected_run_count"],
        "run_matrix": _run_matrix_document(),
    }


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_r639_panel_and_prepared(root)
    universe = loaded["universe"]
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
        "industry_neutral_score_diagnostics": loaded["neutral_diagnostics"],
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "expected_run_count": _constants()["expected_run_count"],
        "run_matrix": _run_matrix_document(),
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


def _relative_metrics_for_variant(
    variant: str, runs: dict[str, dict[str, Any]], hs300: dict[str, float], equal_weight: dict[str, float]
) -> dict[str, Any]:
    return _r578()._relative_metrics(
        runs[f"{variant}|full|2x"],
        runs[f"{variant}|recent|2x"],
        runs[f"{variant}|validation|2x"],
        hs300,
        equal_weight,
    )


def _static_control_consistency(
    runs: dict[str, dict[str, Any]], actual_relative: dict[str, Any]
) -> dict[str, Any]:
    r630_result = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    expected_variants = r630_result["metrics"]["variants"]["static_equal"]
    rows: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for window, costs in _constants()["costs"].items():
        for cost in costs:
            actual = runs[f"static13_control|{window}|{cost}"]
            expected = expected_variants[window][cost]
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
                    "actual_excess_hs300_annual": actual["metrics"].get("excess_hs300_annual"),
                    "expected_excess_hs300_annual": expected["metrics"].get("excess_hs300_annual"),
                    "actual_validation_excess_hs300_annual": (
                        actual_relative.get("validation_excess_hs300_annual")
                        if window == "validation" and cost == "2x"
                        else None
                    ),
                    "expected_validation_excess_hs300_annual": (
                        r630_result["metrics"]["control_relative_metrics"].get(
                            "validation_excess_hs300_annual"
                        )
                        if window == "validation" and cost == "2x"
                        else None
                    ),
                }
            )
    if len(rows) != 9:
        raise RuntimeError("R639 static control comparison row count != 9")
    expected_relative = r630_result["metrics"]["control_relative_metrics"]
    if actual_relative != expected_relative:
        mismatches.append("control_relative_metrics")
    if mismatches:
        raise RuntimeError(f"R639 static13_control does not reproduce R630: {mismatches}")
    return {
        "pass": not mismatches,
        "compared_run_count": len(rows),
        "mismatches": mismatches,
        "expected_r630_static_relative": expected_relative,
        "actual_r630_static_relative": actual_relative,
        "r630_static_relative_equal": actual_relative == expected_relative,
        "rows": rows,
    }


def _comparison_vs_r630(variants: dict[str, Any]) -> list[dict[str, Any]]:
    r630_result = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))
    base = r630_result["metrics"]["variants"]["static_equal"]
    rows: list[dict[str, Any]] = []
    for variant in _constants()["variants"]:
        for window, costs in _constants()["costs"].items():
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
    if len(rows) != _constants()["expected_run_count"]:
        raise RuntimeError("R639 comparison_vs_r630 row count mismatch")
    return rows


def _industry_mechanism(runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Validation 行业结构披露，复用 R637A 的行业归因口径。"""
    r637a = _r637a()
    constants = _constants()
    validation_start = constants["validation_start"]
    control_curve = runs["static13_control|validation|2x"]["curve"]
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
            for variant in constants["variants"]
            for trade in runs[f"{variant}|validation|2x"]["trades"]
        }
    )
    prices = r637a._prices_for_dates(
        _paths()["root"], dates + ["2024-12-31"], all_symbols
    )
    tables: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    for variant in constants["variants"]:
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
            "l1_weight_distance": round(l1, 10),
            "industry_coverage": table["industry_coverage"],
            "portfolio_days_with_positions": table["portfolio_days_with_positions"],
            "target_industries": targets,
        }
    control = summary["static13_control"]
    for variant in constants["primary_variants"]:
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
                    float(current["portfolio_weight"]) - float(base["portfolio_weight"]), 10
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
            f"R639 industry control L1 does not reproduce R637A: {reference_l1} != {control['l1_weight_distance']}"
        )
    return {
        "validation_dates": len(dates),
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
        "industry_source_sha256": constants["expected_industry_sha256"],
        "variants": summary,
        "tables": tables,
        "r637a_static_equal_reference_l1": round(reference_l1, 10),
    }


def _beta_mechanism(runs: dict[str, dict[str, Any]], hs300: dict[str, float]) -> dict[str, Any]:
    """Validation 日超额对 HS300 的 NW20 HAC 回归，复用 R637A 口径。"""
    r637a = _r637a()
    constants = _constants()
    out: dict[str, Any] = {}
    for variant in constants["variants"]:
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
    control = out["static13_control"]
    reference = json.loads(
        _paths()["r637a_result"].read_text(encoding="utf-8")
    )["metrics"]["windows"]["validation"]["static_equal"]["beta_regression"]
    for key in ("beta", "beta_strategy", "alpha_annualized", "beta_newey_west_t"):
        if abs(float(control[key if key != "beta" else "beta_excess"]) - float(reference[key])) > 1e-8:
            raise RuntimeError(
                f"R639 beta control does not reproduce R637A: {key} {control.get(key)} != {reference[key]}"
            )
    for variant in constants["primary_variants"]:
        current = out[variant]
        current["beta_excess_change_vs_control"] = round(
            float(current["beta_excess"]) - float(control["beta_excess"]), 10
        )
        current["beta_strategy_change_vs_control"] = round(
            float(current["beta_strategy"]) - float(control["beta_strategy"]), 10
        )
    return {
        "window": "validation",
        "method": "y_t = daily strategy excess vs HS300; y = alpha + beta_excess * x + eps; Bartlett Newey-West HAC lag=20; beta_strategy = beta_excess + 1",
        "variants": out,
        "r637a_static_equal_reference": reference,
    }


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str) -> Any:
    """发布结果；R638/R640 并行写 ledger 时按 5-30s 退避最多 10 次。"""
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r639_industry_neutral_score_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R639: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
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
    prepared_by_window = binding["prepared_by_window"]
    prepared_neutral_by_window = binding["prepared_neutral_by_window"]
    coverage = binding["coverage"]
    hs300 = _r554()._load_hs300_returns(service)
    equal_weight = _r554()._load_equal_weight_returns(candidate_panel)

    runs: dict[str, dict[str, Any]] = {}
    for variant, window, costs in constants["run_matrix"]:
        score_field = constants["score_fields"][variant]
        start, end = constants["windows"][window]
        prepared = (
            prepared_by_window[window]
            if variant == constants["control_variant"]
            else prepared_neutral_by_window[window]
        )
        for cost in costs:
            label = f"r639_{variant}_{window}_{cost}"
            print(f"R639: running {label}", flush=True)
            run = _r578()._run_window(
                runtime_fixed,
                service,
                prepared,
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
                raise RuntimeError(f"R639 manifest hash changed: {manifest_path}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_runtime = manifest.get("runtime") or {}
            frozen_runtime = binding["runtime_code_binding"]
            if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
                raise RuntimeError(f"R639 run code bundle mismatch: {manifest_path}")
            if manifest_runtime.get("code_files") != frozen_runtime["files"]:
                raise RuntimeError(f"R639 run code files mismatch: {manifest_path}")
            run["manifest_path"] = run["formal_evidence"]["manifest_path"]
            run["manifest_sha256"] = manifest_sha
            run["run_id"] = run["formal_evidence"]["run_id"]
            run["metrics"] = _r630()._run_metrics(run, hs300, equal_weight)
            runs[f"{variant}|{window}|{cost}"] = run

    if len(runs) != constants["expected_run_count"]:
        raise RuntimeError(f"R639 run count {len(runs)} != {constants['expected_run_count']}")

    control_relative = _relative_metrics_for_variant(
        constants["control_variant"], runs, hs300, equal_weight
    )
    control_consistency = _static_control_consistency(runs, control_relative)

    relative: dict[str, dict[str, Any]] = {
        variant: _relative_metrics_for_variant(variant, runs, hs300, equal_weight)
        for variant in constants["variants"]
    }
    gate: dict[str, dict[str, Any]] = {}
    mirror: dict[str, dict[str, Any]] = {}
    for variant in constants["primary_variants"]:
        gate[variant] = _evaluate_gate(
            runs,
            primary_variant=variant,
            control_variant=constants["control_variant"],
            control_label="static13",
            primary_relative=relative[variant],
            control_relative=control_relative,
            hs300=hs300,
            equal_weight=equal_weight,
            gate_defs=_gate_definitions(),
            all_variants=constants["variants"],
        )
        mirror[variant] = _evaluate_gate(
            runs,
            primary_variant=constants["control_variant"],
            control_variant=variant,
            control_label="neutralized",
            primary_relative=control_relative,
            control_relative=relative[variant],
            hs300=hs300,
            equal_weight=equal_weight,
            gate_defs=_mirror_gate_definitions(),
            all_variants=constants["variants"],
        )

    failed_variants = [variant for variant, result in gate.items() if not result["pass"]]
    overall_pass = not failed_variants and control_consistency["pass"]
    conclusion = "diagnostic_only" if overall_pass else "rejected"
    research_gate_conclusion = (
        "admitted_on_fixed_current_universe"
        if overall_pass
        else "rejected_on_fixed_current_universe"
    )

    def variant_public(variant: str) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for window in ("full", "train", "validation", "recent"):
            items: dict[str, Any] = {}
            for cost in constants["costs"][window]:
                row = runs[f"{variant}|{window}|{cost}"]
                items[cost] = {
                    "label": row["label"],
                    "start": row["start"],
                    "end": row["end"],
                    "cost": row["cost"],
                    "stats": row["stats"],
                    "trade_count": row["trade_count"],
                    "formal_evidence": row["formal_evidence"],
                    "manifest_sha256": row["manifest_sha256"],
                    "run_id": row["run_id"],
                    "metrics": row["metrics"],
                }
            result[window] = items
        return result

    variants = {variant: variant_public(variant) for variant in constants["variants"]}
    window_rows: list[dict[str, Any]] = []
    for variant in constants["variants"]:
        for window in ("full", "train", "validation", "recent"):
            for cost in constants["costs"][window]:
                row = variants[variant][window][cost]
                metrics = row["metrics"]
                stats = row["stats"]
                window_rows.append(
                    {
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
                        "excess_equal_weight_annual": metrics["excess_equal_weight_annual"],
                        "excess_sharpe": metrics["excess_sharpe"],
                        "downside_capture": metrics["downside_capture"],
                        "upside_capture": metrics["upside_capture"],
                        "returns_observations": metrics["returns_observations"],
                    }
                )
    if len(window_rows) != constants["expected_run_count"]:
        raise RuntimeError(f"R639 window comparison rows {len(window_rows)} != {constants['expected_run_count']}")

    comparison_r630 = _comparison_vs_r630(variants)
    industry_mechanism = _industry_mechanism(runs)
    beta_mechanism = _beta_mechanism(runs, hs300)

    receipt = build_standard_validation_receipt(
        scientific_design()["standard_validation"]["gbm"],
        scientific_design()["standard_validation"]["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R639 standard validation failed: {checked['errors']}")

    negative: list[str] = []
    for variant in constants["primary_variants"]:
        negative.extend(
            f"{variant} {row['gate']}: {row['display']}; threshold {row['threshold']}; {row['gap']}"
            for row in gate[variant]["failed_details"]
        )
    if not negative:
        negative = [
            "none: both static13_industry_neutral and static13_industry_neutral_ep passed all 14 admission checks"
        ]

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for variant in constants["variants"]
        for cost in constants["costs"]["full"]
        for row in [runs[f"{variant}|full|{cost}"]]
    )
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": universe,
        "coverage": coverage,
        "score_binding": binding["score_binding"],
        "industry_binding": binding["industry_binding"],
        "industry_neutralization": binding["neutral_diagnostics"],
        "variants": variants,
        "relative_metrics": relative,
        "control_relative_metrics": control_relative,
        "gate": gate,
        "mirror_gate": mirror,
        "static_control_consistency": control_consistency,
        "research_gate_conclusion": research_gate_conclusion,
        "failed_variants": failed_variants,
        "window_comparison": window_rows,
        "comparison_vs_r630": comparison_r630,
        "industry_mechanism": industry_mechanism,
        "beta_mechanism": beta_mechanism,
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "standard_validation": receipt,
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
            for variant in constants["variants"]
            for window in ("full", "train", "validation", "recent")
            for cost in constants["costs"][window]
        ],
        "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
    }
    gate_results: dict[str, Any] = {
        "primary_variants": list(constants["primary_variants"]),
        "control_variant": constants["control_variant"],
        "overall_pass": overall_pass,
        "failed_variants": failed_variants,
        **{variant: gate[variant] for variant in constants["primary_variants"]},
        "mirror": {
            variant: {
                **mirror[variant],
                "research_gate_conclusion": (
                    "static13_control_admitted_on_fixed_current_universe"
                    if mirror[variant]["pass"]
                    else "static13_control_rejected_on_fixed_current_universe"
                ),
            }
            for variant in constants["primary_variants"]
        },
        "static_control_consistency": {
            "pass": control_consistency["pass"],
            "compared_run_count": control_consistency["compared_run_count"],
            "mismatches": control_consistency["mismatches"],
        },
        "gate_definitions": _gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "research_gate_conclusion": research_gate_conclusion,
    }
    payload_for_md = {
        "research_id": constants["research_id"],
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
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
                sha256(_paths()["r635_result"]),
                sha256(_paths()["r637a_result"]),
                sha256(_paths()["r632b_result"]),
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
    neutral = metrics["industry_neutralization"]
    lines: list[str] = [
        "# R639 — 行业中性化评分（修复行业配置 beta 拖累）",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；research_gate_conclusion=`{payload['research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 固定池：当前 {summary['current_member_count']} 只 → 有 kline 行 {summary['any_kline_count']} 只 → 覆盖 ≥95% 入选 {summary['selected_count']} 只；剔除 {summary['excluded_count']} 只。",
        f"- 行业中性化：13 因子 `static13_industry_neutral` 与 14 因子 `static13_industry_neutral_ep` 分别作为 primary，`static13_control`（R630 static_equal 原样）为共同 control。",
        f"- control 逐位一致性：`{gate['static_control_consistency']['pass']}`（{gate['static_control_consistency']['compared_run_count']} run）。",
    ]
    for variant in constants["primary_variants"]:
        g = gate[variant]
        passed = sum(1 for value in g["checks"].values() if value)
        lines.append(
            f"- `{variant}`：14 条 gate {passed} 通过 / {14 - passed} 失败；失败条目："
            + (", ".join(f"`{name}`" for name in g["failed"]) if g["failed"] else "无")
            + f"；全样本 2x 年化超额 {_fmt_percent(metrics['relative_metrics'][variant]['excess_hs300_annual'])}，"
            + f"validation 2x 年化超额 {_fmt_percent(metrics['relative_metrics'][variant]['validation_excess_hs300_annual'])}。"
        )
    control_rel = metrics["control_relative_metrics"]
    lines.append(
        f"- `static13_control`：全样本 2x 年化超额 {_fmt_percent(control_rel['excess_hs300_annual'])}，"
        f"validation 2x 年化超额 {_fmt_percent(control_rel['validation_excess_hs300_annual'])}。"
    )
    lines += [
        "",
        "## 固定池与冻结口径",
        "",
        f"- `current_members.json`：`{universe['current_members']['path']}`，as_of `{universe['current_members']['as_of']}`，source `{universe['current_members']['source']}`，fetch `{universe['current_members']['fetched_at']}`，count {universe['current_members']['count']}。",
        f"- coverage window `{universe['coverage_window']['start']}..{universe['coverage_window']['end']}`，{universe['coverage_window']['sessions']} sessions；阈值 ≥{universe['coverage_threshold']:.0%}。",
        f"- 入选 {summary['selected_count']} 只；selected_min_coverage={summary['selected_min_coverage']:.2%}，median={summary['selected_median_coverage']:.2%}，mean={summary['selected_mean_coverage']:.2%}，full-725={summary['selected_full_725_count']}。",
        f"- fixed-pool symbols `{universe['selected_symbols_sha256']}`；coverage table `{universe['coverage_table_sha256']}`；exclusion table `{universe['exclusion_table_sha256']}`。",
        "",
        "## 行业中性化方法",
        "",
        f"- 方法：{neutral['method']}。",
        f"- 行业内 bucket 定义：{neutral['bucket_size_definition']}；阈值 <{neutral['min_industry_bucket']} 回退全池 rank；{neutral['fallback_rule']}。",
        f"- null 语义：{neutral['null_semantics']}。",
        f"- industry_history：`{metrics['industry_binding']['path']}`，sha256 `{metrics['industry_binding']['sha256']}`，rows {metrics['industry_binding']['rows']}，symbols {metrics['industry_binding']['symbols']}，industries {metrics['industry_binding']['industries']}。",
        f"- industry_l1 null symbol-days：{neutral['industry_l1_null_symbol_days']}（{neutral['industry_l1_null_ratio']:.4%}）。",
        f"- EP 定义：`{neutral['ep_factor']['factor_id']}`，direction=`{neutral['ep_factor']['evaluation_direction']}`，fingerprint=`{neutral['ep_factor']['custom_file_sha256']}`，non-null ratio={neutral['ep_factor']['non_null_ratio_full']:.4%}。",
        f"- 分数覆盖：13 因子非空 {neutral['score13_non_null']}/{neutral['score_rows']}，14 因子非空 {neutral['score14_non_null']}/{neutral['score_rows']}。",
        "",
        "### 回退频率（full 2022-05-05..2026-11-05）",
        "",
        "| factor | eligible symbol-days | fallback symbol-days | fallback rate | small bucket share |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for factor in sorted(neutral["fallback_full"]):
        row = neutral["fallback_full"][factor]
        lines.append(
            f"| {factor} | {row['eligible_symbol_days']} | {row['fallback_symbol_days']} | {row['fallback_rate']:.2%} | {row['small_bucket_share'] if row['small_bucket_share'] is not None else 'null'} |"
        )
    lines += [
        "",
        "## 全量结果（27 run）",
        "",
        "| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_sharpe | downside | upside | trades |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["window_comparison"]:
        lines.append(
            f"| {row['variant']} | {row['window']} | {row['cost']} | {_fmt_percent(row['total_return'])} | {_fmt_percent(row['annual_return'])} | {_fmt_num(row['sharpe'])} | {_fmt_percent(row['max_drawdown'])} | {_fmt_percent(row['excess_hs300_annual'])} | {_fmt_num(row['excess_sharpe'])} | {_fmt_num(row['downside_capture'])} | {_fmt_num(row['upside_capture'])} | {row['trade_count']} |"
        )
    lines += [
        "",
        "## 与 R630 static 对照",
        "",
        "| variant | window | cost | excess_hs300_annual | R630 static | delta |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for row in metrics["comparison_vs_r630"]:
        lines.append(
            f"| {row['variant']} | {row['window']} | {row['cost']} | {_fmt_percent(row['window_excess_hs300_annual'])} | {_fmt_percent(row['r630_static_window_excess_hs300_annual'])} | {_fmt_percent(row['delta_window_excess_hs300_annual'])} |"
        )
    lines += ["", "### validation 改善幅度（2x，相对 R630 static）", ""]
    for variant in constants["primary_variants"]:
        rel = metrics["relative_metrics"][variant]
        delta = float(rel["validation_excess_hs300_annual"]) - float(
            control_rel["validation_excess_hs300_annual"]
        )
        total_delta = (
            float(metrics["variants"][variant]["validation"]["2x"]["stats"]["total_return"])
            - float(metrics["variants"][constants["control_variant"]]["validation"]["2x"]["stats"]["total_return"])
        )
        lines.append(
            f"- `{variant}`：validation 年化超额 {_fmt_percent(rel['validation_excess_hs300_annual'])} vs control {_fmt_percent(control_rel['validation_excess_hs300_annual'])}，改善 {_fmt_percent(delta)}；validation total return 改善 {_fmt_percent(total_delta)}。"
        )
    lines += [
        "",
        "## Gate 判定（逐 variant 14 条）",
        "",
    ]
    for variant in constants["primary_variants"]:
        g = gate[variant]
        lines += [
            f"### {variant}",
            "",
            f"结论：`{'PASS' if g['pass'] else 'FAIL'}`；失败：{', '.join('`'+name+'`' for name in g['failed']) if g['failed'] else '无'}。",
            "",
            "| check | value | threshold | pass | gap |",
            "| --- | ---: | ---: | --- | --- |",
        ]
        for row in g["table"]:
            lines.append(
                f"| {row['check']} | {row.get('display', row.get('value'))} | {row['threshold']} | {row['pass']} | {row['gap']} |"
            )
        lines.append("")
    lines += [
        "### Mirror（static13_control 作 primary，各中性化 variant 作 control；仅披露，不改 primary gate）",
        "",
    ]
    for variant in constants["primary_variants"]:
        mg = gate["mirror"][variant]
        passed = sum(1 for value in mg["checks"].values() if value)
        lines.append(
            f"- `{variant}`：{passed}/14 通过；失败：{', '.join('`'+name+'`' for name in mg['failed']) if mg['failed'] else '无'}；research_gate_conclusion=`{mg['research_gate_conclusion']}`。"
        )
    lines += [
        "",
        "## Control 逐位一致性",
        "",
        f"- pass=`{gate['static_control_consistency']['pass']}`；compared_run_count={gate['static_control_consistency']['compared_run_count']}；mismatches={gate['static_control_consistency']['mismatches']}。",
        "",
        "## 行业机制验证（validation，2x）",
        "",
        "| variant | L1 weight distance | L1 delta vs control | 电子 Wp | 电子 Wb | 电子 diff | 有色 Wp | 有色 Wb | 有色 diff | 通信 Wp | 通信 Wb | 通信 diff |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in constants["variants"]:
        item = metrics["industry_mechanism"]["variants"][variant]
        targets = item["target_industries"]
        def target_values(name: str) -> tuple[str, str, str]:
            row = targets.get(name)
            if row is None:
                return "null", "null", "null"
            return _fmt_percent(row["portfolio_weight"]), _fmt_percent(row["hs300_weight"]), _fmt_percent(row["weight_diff"])
        e = target_values("电子")
        n = target_values("有色金属")
        c = target_values("通信")
        lines.append(
            f"| {variant} | {item['l1_weight_distance']:.4f} | {_fmt_percent(item.get('l1_delta_vs_control'))} | {e[0]} | {e[1]} | {e[2]} | {n[0]} | {n[1]} | {n[2]} | {c[0]} | {c[1]} | {c[2]} |"
        )
    lines += [
        "",
        "### 电子/有色/通信配置变化（相对 control）",
        "",
        "| variant | 电子 weight change | 电子 diff change | 有色 weight change | 有色 diff change | 通信 weight change | 通信 diff change |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in constants["primary_variants"]:
        targets = metrics["industry_mechanism"]["variants"][variant]["target_industries"]
        def change(name: str, key: str) -> str:
            row = targets.get(name)
            return _fmt_percent(row.get(key)) if row is not None else "null"
        lines.append(
            f"| {variant} | {change('电子','weight_change_vs_control')} | {change('电子','weight_diff_change_vs_control')} | {change('有色金属','weight_change_vs_control')} | {change('有色金属','weight_diff_change_vs_control')} | {change('通信','weight_change_vs_control')} | {change('通信','weight_diff_change_vs_control')} |"
        )
    lines += [
        "",
        "## Beta 机制验证（validation 日超额对 HS300，NW20 HAC）",
        "",
        "| variant | observations | beta_excess | beta_strategy | beta t | beta p | alpha annualized | alpha p | beta change vs control |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in constants["variants"]:
        item = metrics["beta_mechanism"]["variants"][variant]
        lines.append(
            f"| {variant} | {item['observations']} | {_fmt_num(item['beta_excess'])} | {_fmt_num(item['beta_strategy'])} | {_fmt_num(item['beta_newey_west_t'])} | {_fmt_num(item['beta_p_two_sided'])} | {_fmt_percent(item['alpha_annualized'])} | {_fmt_num(item['alpha_p_two_sided'])} | {_fmt_percent(item.get('beta_excess_change_vs_control'))} |"
        )
    lines += [
        "",
        "### 机制解读",
        "",
        f"- control validation L1={metrics['industry_mechanism']['variants']['static13_control']['l1_weight_distance']:.4f}，与 R637A static_equal 参考 L1={metrics['industry_mechanism']['r637a_static_equal_reference_l1']:.4f} 一致。",
    ]
    for variant in constants["primary_variants"]:
        item = metrics["industry_mechanism"]["variants"][variant]
        beta = metrics["beta_mechanism"]["variants"][variant]
        lines.append(
            f"- `{variant}`：L1 变化 {_fmt_percent(item.get('l1_delta_vs_control'))}（负=更接近 HS300），beta_excess 变化 {_fmt_percent(beta.get('beta_excess_change_vs_control'))}（正=向 0 靠近），validation 年化超额变化 {_fmt_percent(float(metrics['relative_metrics'][variant]['validation_excess_hs300_annual']) - float(control_rel['validation_excess_hs300_annual']))}。"
        )
    lines += [
        "",
        "## 负知识",
        "",
    ]
    negative = payload.get("negative_knowledge") or []
    if negative:
        lines.extend(f"- {item}" for item in negative)
    else:
        lines.append("- 无。")
    lines += [
        "",
        "## 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in _known_limits())
    lines += [
        "",
        "## 证据哈希与运行清单",
        "",
        f"- runner：`{Path(__file__).resolve().relative_to(ROOT).as_posix()}` sha256 `{sha256(Path(__file__))}`。",
        f"- preregistration：`{RESEARCH_PREREGISTRATION}` sha256 `{verify_sidecar(_paths()['prereg'])}`。",
        f"- result：`{_paths()['result'].relative_to(ROOT).as_posix()}`（结果发布时生成 sidecar）。",
        f"- markdown：`{_paths()['markdown'].relative_to(ROOT).as_posix()}`（结果发布时生成 sidecar）。",
        f"- run_count：{metrics['run_count']}；run matrix：{len(metrics['run_matrix'])} 行。",
        "",
        "### Run manifests",
        "",
        "| variant | window | cost | run_id | manifest_sha256 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in metrics["run_manifests"]:
        lines.append(
            f"| {row['variant']} | {row['window']} | {row['cost']} | {row['run_id']} | {row['manifest_sha256']} |"
        )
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
                    "preregistration": path.relative_to(ROOT).as_posix(),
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
        raise FileExistsError("R639 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:  # fail closed and retain evidence
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R639 failed; attempt record written to {attempt}", file=sys.stderr)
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
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "failed_variants": payload["gate_results"]["failed_variants"],
                "gate_checks": {
                    variant: payload["gate_results"][variant]["checks"]
                    for variant in _constants()["primary_variants"]
                },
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
                "control_consistency": payload["gate_results"]["static_control_consistency"],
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
