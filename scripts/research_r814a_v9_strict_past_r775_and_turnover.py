#!/usr/bin/env python3
"""R814 compares strict-past R775 and asset turnover on repaired v9 inputs.

Score construction and diagnostics are return-free. Formal backtests require a
frozen, committed preregistration and are intentionally not run in Phase A.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import preflight_r802_signal_equivalence as axis  # noqa: E402
import preflight_r803_real_inputs as real_inputs  # noqa: E402
import research_r651_ep_risk_reward_library as r651  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
    plot_gbm_constraints,
    plot_gbm_distribution,
    summarize_gbm_paths,
)
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402

RESEARCH_ID = "R814A"
RESEARCH_TYPE = "project_formal"
PREFIX = "r814a_v9_strict_past_r775_and_turnover"
RUNNER = "scripts/research_r814a_v9_strict_past_r775_and_turnover.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r814a_v9_strict_past_r775_and_turnover_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
PLAN = "docs/research-audits/2026-12-20-r814-v9-strict-past-r775-and-turnover-plan.md"
TEST_FILE = "backend/tests/test_research_r814_v9_strict_past_r775_and_turnover.py"
TRIAL_FAMILY_ID = "r814a_v9_strict_past_r775_and_turnover"

CONTROL = "static13_cq_v9_pit"
STRICT_PAST = "strict_past_r775_v9_pit"
TURNOVER = "static13_cq_v9_pit_plus_asset_turnover_w0p05"
VARIANTS = (CONTROL, STRICT_PAST, TURNOVER)
SCORE_FIELDS = VARIANTS
DATASET_V9 = "alt_hs300_v9_sh_pit_2026_11_05"
TURNOVER_FIELD = "asset_turnover_ttm"
TURNOVER_WEIGHT = 0.05

COVERAGE_START = date(2022, 1, 5)
START = date(2022, 5, 5)
END = date(2026, 11, 5)
WINDOWS = ("f1", "f2", "f3", "train", "validation", "recent", "full")
GBM_PATH_COUNT = 100
GBM_BETAS = (0.0, 0.5)
GBM_COSTS = (2, 3, 5)
GBM_EVALUATION_DAYS = 126
GBM_ASSET_COUNT = 30
MAX_POSITIONS = 10
MAX_HOLD_DAYS = 60
TRIAL_SEED = 814

R630_PREREG = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json"
R630_RESULT = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
R809_PREREG = ROOT / "data/factor_research/research/r809_strict_past_asset_turnover_preregistration.json"
R809_RESULT = ROOT / "data/factor_research/research/r809_strict_past_asset_turnover_result.json"
R811A_PREREG = ROOT / "data/factor_research/research/r811a_v9_pit_float_core_and_fund_qoq_preregistration.json"
R811A_RESULT = ROOT / "data/factor_research/research/r811a_v9_pit_float_core_and_fund_qoq_result.json"
H00300_SNAPSHOT = ROOT / "data/research/r798_hs300_total_return/h00300_total_return.parquet"
H00300_MANIFEST = H00300_SNAPSHOT.with_name("manifest.json")
RESULT = PREREG.with_name(f"{PREFIX}_result.json")
RESULT_MARKDOWN = PREREG.with_name(f"{PREFIX}_result.md")
ATTEMPT = PREREG.with_name(f"{PREFIX}_attempt.json")

LIMITS = [
    "样本固定为 R630 当前 283 只成分，存在幸存者偏差；历史区间并非独立样本外验证。",
    "R775 宏观门控仅使用 v9 市场因子和严格过去 252 个有限观测；分数复原不证明生产数据质量。",
    "资产周转率按本地 PIT 财报构造，缺失时保留 v9 静态对照分数；增量是组合级结果而非孤立因果系数。",
    "参数、权重、股票池和窗口均固定；validation/recent/full 只确认或披露，不回选参数。",
    "仅执行项目正式历史回测和合成 GBM 压力验证；不联网、不调度、不生成订单、不激活版本。",
]


def _r811a_module() -> Any:
    import research_r811a_v9_pit_float_core_and_fund_qoq as module

    return module


def _r578_module() -> Any:
    import research_r578_macro_gated_portfolio as module

    return module


def formal_cells() -> list[tuple[str, str]]:
    return [
        *((window, "2x") for window in WINDOWS),
        *((window, "3x") for window in ("train", "validation", "recent", "full")),
        ("full", "5x"),
    ]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"preregistration or sidecar is missing: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    digest = sha256(path)
    if len(parts) != 2 or parts[1] != path.name or parts[0] != digest:
        raise ValueError(f"invalid SHA-256 sidecar: {sidecar}")
    return digest


def verify_git_push(prereg_path: Path, expected_sha256: str) -> None:
    relative = Path(prereg_path).resolve().relative_to(ROOT).as_posix()
    for ref in ("HEAD", "origin/main"):
        completed = subprocess.run(
            ["git", "show", f"{ref}:{relative}"],
            cwd=ROOT,
            check=False,
            capture_output=True,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"R814 preregistration is not present in {ref}")
        if hashlib.sha256(completed.stdout).hexdigest() != expected_sha256:
            raise RuntimeError(f"R814 preregistration differs from {ref}")


def _selected_symbols(root: Path) -> list[str]:
    payload = json.loads((root / R630_RESULT.relative_to(ROOT)).read_bytes())
    values = payload.get("metrics", {}).get("universe", {}).get("selected_symbols", [])
    symbols = sorted(str(value) for value in values)
    if len(symbols) != 283 or len(set(symbols)) != 283:
        raise ValueError("R814 requires exactly 283 unique frozen R630 symbols")
    return symbols


def _filter_axis(frame: pl.DataFrame, symbols: Sequence[str]) -> pl.DataFrame:
    from app.data_quality.kline_partitions import non_trading_day_filter

    return frame.filter(
        non_trading_day_filter()
        & pl.col("symbol").is_in(list(symbols))
        & pl.col("date").is_between(COVERAGE_START, END, closed="both")
    ).sort("date", "symbol")


def _load_score_inputs(
    root: Path, runtime: Mapping[str, Any], symbols: Sequence[str]
) -> dict[str, Any]:
    from app.data_quality.kline_partitions import non_trading_day_filter
    from app.factor_research.extended_parameter_data import load_existing_market_factors

    data_dir = root / "data"
    coverage = runtime["coverage"]
    kline_root = data_dir / "kline_daily_enriched"
    paths = sorted(
        path
        for path in kline_root.glob("date=*/part.parquet")
        if COVERAGE_START <= date.fromisoformat(path.parent.name[5:]) <= END
    )
    if not paths:
        raise FileNotFoundError(kline_root)
    prices = coverage._scan(
        paths, (*coverage.PRICE_FIELDS, *coverage.DEPENDENCIES), list(symbols)
    ).filter(
        non_trading_day_filter()
        & pl.col("date").is_between(COVERAGE_START, END, closed="both")
    ).with_columns(pl.coalesce("raw_close", "close").alias("raw_close"))

    r811a = _r811a_module()
    factors = r811a.load_dataset_factors(root, DATASET_V9)
    factors = _filter_axis(factors, symbols)
    core_fields = sorted(runtime["r578"].FACTOR_DIRECTIONS)
    factors = factors.select("date", "symbol", *core_fields)

    snapshot = runtime["financial"].load_fundamental_snapshot(data_dir)
    if snapshot is None:
        raise ValueError("missing local financial snapshot")
    holders = coverage._holder_source(data_dir / "research/r87_sina_holder_full", list(symbols))
    if holders.is_empty():
        raise ValueError("missing R711 holder source")
    pairs = runtime["r578"].load_confirmed_pairs(root)
    macro_map = {str(row["macro_id"]): str(row["macro_id"]) for row in pairs}
    macro = load_existing_market_factors(data_dir, macro_map, dataset_id=DATASET_V9)
    macro = macro.filter(
        non_trading_day_filter() & (pl.col("date") <= END)
    ).sort("date")

    old_axis_start = axis.START
    try:
        axis.START = COVERAGE_START
        raw = axis._raw_inputs(prices, factors, snapshot, holders, root, dict(runtime))
    finally:
        axis.START = old_axis_start
    raw = _filter_axis(raw, symbols)
    if raw.is_empty() or macro.is_empty():
        raise ValueError("R814 v9 PIT scoring inputs are empty over the fixed coverage axis")
    return {
        "symbols": list(symbols),
        "paths": paths,
        "prices": prices,
        "factors": factors,
        "snapshot": snapshot,
        "holders": holders,
        "macro": macro,
        "pairs": pairs,
        "raw_v9": raw,
    }


def _compose_score_panel(
    control_components: pl.DataFrame,
    r775_scores: pl.DataFrame,
    turnover_values: pl.DataFrame,
) -> pl.DataFrame:
    keys = ["date", "symbol"]
    required = set(keys) | {"_r811_component_control"}
    missing = sorted(required - set(control_components.columns))
    if missing:
        raise ValueError(f"R814 control components missing fields: {missing}")
    if not set([*keys, axis.CANDIDATE]).issubset(r775_scores.columns):
        raise ValueError("R814 strict-past score frame is incomplete")
    if not set([*keys, TURNOVER_FIELD]).issubset(turnover_values.columns):
        raise ValueError("R814 turnover panel is incomplete")

    joined = control_components.select(
        *keys, pl.col("_r811_component_control").alias(CONTROL)
    ).join(
        r775_scores.select(*keys, pl.col(axis.CANDIDATE).alias(STRICT_PAST)),
        on=keys,
        how="inner",
        validate="1:1",
    ).join(
        turnover_values.select(*keys, TURNOVER_FIELD),
        on=keys,
        how="left",
        validate="1:1",
    )
    ranked = joined.with_columns(
        _turnover_rank_expr()
    )
    return ranked.with_columns(
        pl.when(pl.col("_at_rank").is_not_null())
        .then(
            (
                pl.col(CONTROL) / 100.0
                + TURNOVER_WEIGHT * pl.col("_at_rank")
            )
            / (1.0 + TURNOVER_WEIGHT)
            * 100.0
        )
        .otherwise(pl.col(CONTROL))
        .alias(TURNOVER)
    ).select(*keys, *SCORE_FIELDS).sort("date", "symbol")


def _turnover_rank_expr() -> pl.Expr:
    r811a = _r811a_module()
    r635 = r811a.r714.r654._r644()._r635()
    return (
        r635._directional_percentile_expr(TURNOVER_FIELD, "high")
        .cast(pl.Float64)
        .alias("_at_rank")
    )


def _assert_control_equivalence(
    control: pl.DataFrame, r775_scores: pl.DataFrame
) -> dict[str, Any]:
    paired = control.select(
        "date", "symbol", pl.col("_r811_component_control").alias("_r811_control")
    ).join(
        r775_scores.select("date", "symbol", pl.col(axis.CONTROL).alias("_r775_control")),
        on=["date", "symbol"],
        how="inner",
        validate="1:1",
    )
    if not paired.height:
        raise ValueError("R814 control equivalence has no overlapping score rows")
    if paired.select(
        (pl.col("_r811_control").is_null() != pl.col("_r775_control").is_null()).any()
    ).item():
        raise ValueError("R814 R811A and R802 control null masks differ")
    differences = paired.select(
        (pl.col("_r811_control") - pl.col("_r775_control")).abs().max()
    ).item()
    maximum = float(differences or 0.0)
    if not math.isfinite(maximum) or maximum >= 1e-9:
        raise ValueError(f"R814 R811A and R802 static13_cq differ by {maximum}")
    return {"rows": paired.height, "max_abs_delta": maximum, "tolerance": 1e-9}


def score_preflight(root: Path = ROOT) -> dict[str, Any]:
    """Build R814 scores and input-only diagnostics without return labels."""
    root = Path(root)
    symbols = _selected_symbols(root)
    runtime = axis._runtime(root)
    loaded_inputs = _load_score_inputs(root, runtime, symbols)
    raw = loaded_inputs["raw_v9"]
    if any("forward_return" in name.casefold() for name in raw.columns):
        raise ValueError("R814 score construction forbids forward-return labels")

    _, gate_new, gate_changes = real_inputs._gate_frames(
        loaded_inputs["macro"], loaded_inputs["pairs"], runtime
    )
    r775_scores = axis.materialize_scores(raw, gate_new, runtime)
    r811a = _r811a_module()
    factors_on_raw = loaded_inputs["factors"].join(
        raw.select("date", "symbol"), on=["date", "symbol"], how="semi"
    )
    components = r811a.score_components_for_work_panel(raw, factors_on_raw)
    control_equivalence = _assert_control_equivalence(components, r775_scores)

    import research_r787_asset_turnover as r787
    import research_r807_corrected_r714_replay as r807

    with r807.frozen_r630_member_scope():
        turnover_panel = r787.load_factor_panel(TURNOVER_FIELD)
    turnover_panel = _filter_axis(turnover_panel, symbols)
    scores = _compose_score_panel(components, r775_scores, turnover_panel)
    if scores.height != raw.height:
        raise ValueError("R814 score rows do not cover the complete raw v9 axis")

    context = r811a._market_context(root, symbols)
    return {
        "scores": scores,
        "r775_scores": r775_scores,
        "control_components": components,
        "base_data": context,
        "raw_v9": raw,
        "gate_new": gate_new,
        "gate_changes": gate_changes,
        "control_equivalence": control_equivalence,
        "input_diagnostics": {
            "fixed_symbols": len(symbols),
            "symbols_sha256": hashlib.sha256(
                json.dumps(symbols, separators=(",", ":")).encode("utf-8")
            ).hexdigest(),
            "coverage_start": COVERAGE_START.isoformat(),
            "score_start": START.isoformat(),
            "score_end": END.isoformat(),
            "raw_rows": raw.height,
            "score_rows": scores.height,
            "score_dates": scores.get_column("date").n_unique(),
            "turnover_non_null": scores.get_column(TURNOVER).is_not_null().sum(),
            "control_equivalence": control_equivalence,
            "gate_changes": gate_changes,
            "return_metrics_computed": False,
            "ic_computed": False,
        },
    }


def _prepare_windows(data: Mapping[str, Any], scores: pl.DataFrame) -> dict[str, Any]:
    r811a = _r811a_module()
    r578 = _r578_module()
    prep_panel = scores.select(
        "date",
        "symbol",
        pl.col(CONTROL).alias("score"),
        pl.col(CONTROL).alias("core_score"),
    )
    originals: dict[str, Any] = {}
    for window in WINDOWS:
        start, end = r811a._window_bounds(window)
        originals[window] = r578._prepare(
            data["runtime_fixed"], data["service"], prep_panel, start, end
        )
    prepared: dict[str, Any] = {}
    previews: dict[str, Any] = {}
    score_binding: dict[str, dict[str, str]] = {}
    for window in WINDOWS:
        item = data["p5"]._extend_prepared_with_panel(originals[window], scores, list(SCORE_FIELDS))
        prepared[window] = item
        previews[window] = r811a.r714.r630._prepared_preview(item)
        score_binding[window] = {
            field: r811a.r714.r630.array_digest(item.market_data.fields[field])
            for field in SCORE_FIELDS
        }
    return {
        "prepared_by_window": prepared,
        "prepared_matrix": previews,
        "score_binding": score_binding,
        "score_panel": scores,
    }


def _parent_artifact(path: Path, research_id: str) -> tuple[dict[str, Any], str]:
    digest = verify_sidecar(path)
    payload = json.loads(path.read_bytes())
    if payload.get("research_id") != research_id:
        raise ValueError(f"parent artifact identity mismatch: {path.name}")
    return payload, digest


def _parent_bindings(root: Path) -> dict[str, Any]:
    root = Path(root)
    r630_prereg_sha = verify_sidecar(root / R630_PREREG.relative_to(ROOT))
    r630_result_sha = verify_sidecar(root / R630_RESULT.relative_to(ROOT))
    r809_prereg, r809_prereg_sha = _parent_artifact(
        root / R809_PREREG.relative_to(ROOT), "R809"
    )
    r809_result, r809_result_sha = _parent_artifact(
        root / R809_RESULT.relative_to(ROOT), "R809"
    )
    r811a_prereg, r811a_prereg_sha = _parent_artifact(
        root / R811A_PREREG.relative_to(ROOT), "R811A"
    )
    r811a_result, r811a_result_sha = _parent_artifact(
        root / R811A_RESULT.relative_to(ROOT), "R811A"
    )
    for name, result, prereg_sha in (
        ("R809", r809_result, r809_prereg_sha),
        ("R811A", r811a_result, r811a_prereg_sha),
    ):
        if result.get("preregistration_sha256") != prereg_sha:
            raise ValueError(f"{name} published result does not bind its preregistration")
    return {
        "r630_preregistration_sha256": r630_prereg_sha,
        "r630_result_sha256": r630_result_sha,
        "r809_preregistration": r809_prereg,
        "r809_result": r809_result,
        "r809_preregistration_sha256": r809_prereg_sha,
        "r809_result_sha256": r809_result_sha,
        "r811a_preregistration": r811a_prereg,
        "r811a_result": r811a_result,
        "r811a_preregistration_sha256": r811a_prereg_sha,
        "r811a_result_sha256": r811a_result_sha,
    }


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "suite_version": "v1",
        "gbm": {
            "required": True,
            "path_count": GBM_PATH_COUNT,
            "scenarios": 4,
            "correlation_betas": list(GBM_BETAS),
            "cost_multipliers": list(GBM_COSTS),
            "evaluation_days": GBM_EVALUATION_DAYS,
            "asset_count": GBM_ASSET_COUNT,
        },
        "parameter_mc": {
            "status": "fixed_frozen",
            "reason": "One strict-past R775 candidate and one fixed 0.05 turnover blend; no grid search.",
        },
    }


def preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    r811a = _r811a_module()
    r578 = _r578_module()
    preflight = score_preflight(root)
    prepared = _prepare_windows(preflight["base_data"], preflight["scores"])
    parents = _parent_bindings(root)
    dataset = r811a.dataset_binding(root, DATASET_V9)
    if not H00300_SNAPSHOT.is_file() or not H00300_MANIFEST.is_file():
        raise FileNotFoundError("R798 H00300 official benchmark snapshot is unavailable")
    runtime_binding = r811a._runtime_code_binding()
    kline_hashes, kline_details = r811a._kline_bindings(
        preflight["base_data"], prepared["prepared_matrix"]
    )
    input_hashes: dict[str, str] = {
        **kline_hashes,
        "v9_dataset_config_sha256": dataset["config_sha256"],
        "v9_dataset_tree_sha256": dataset["timeseries_tree_sha256"],
        "financial_income_part_sha256": sha256(root / "data/financials/income/part.parquet"),
        "financial_balance_sheet_part_sha256": sha256(
            root / "data/financials/balance_sheet/part.parquet"
        ),
        "source_r630_preregistration_sha256": parents["r630_preregistration_sha256"],
        "source_r630_result_sha256": parents["r630_result_sha256"],
        "source_r809_preregistration_sha256": parents["r809_preregistration_sha256"],
        "source_r809_result_sha256": parents["r809_result_sha256"],
        "source_r811a_preregistration_sha256": parents["r811a_preregistration_sha256"],
        "source_r811a_result_sha256": parents["r811a_result_sha256"],
        "h00300_snapshot_sha256": sha256(H00300_SNAPSHOT),
        "h00300_manifest_sha256": sha256(H00300_MANIFEST),
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "r814_runner_sha256": sha256(root / RUNNER),
        "r814_test_sha256": sha256(root / TEST_FILE),
        "r814_plan_sha256": sha256(root / PLAN),
    }
    for window, preview in prepared["prepared_matrix"].items():
        for field in ("symbols", "dates", "rows"):
            input_hashes[f"prepared_matrix_{window}_{field}"] = str(preview[field])
        input_hashes[f"prepared_matrix_{window}_close_sha256"] = str(preview["close_sha256"])
        for variant in SCORE_FIELDS:
            input_hashes[f"prepared_matrix_{window}_{variant}"] = prepared["score_binding"][
                window
            ][variant]

    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "固定 R630 283 股池和 v9 PIT 输入下，严格过去宏观门控的 R775 分数及固定 0.05 asset_turnover_ttm 增量如何改变成本后组合画像？",
        "hypothesis": "严格过去宏观门控的 R775 与 v9 static13+CQ 基线可能产生不同风险收益；固定 0.05 高方向资产周转率混合的增量方向不预设。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(root / RUNNER),
        "data_source": "project",
        "input_hashes": input_hashes,
        "parameters": {
            "plan": PLAN,
            "test_file": TEST_FILE,
            "trial_family_id": TRIAL_FAMILY_ID,
            "portfolio_binding_required": True,
            "coverage_start": COVERAGE_START.isoformat(),
            "start": START.isoformat(),
            "end": END.isoformat(),
            "fixed_universe": "R630 frozen 283-symbol pool",
            "fixed_universe_symbols_sha256": preflight["input_diagnostics"]["symbols_sha256"],
            "dataset": dataset,
            "financial_sources": [
                "data/financials/income/part.parquet",
                "data/financials/balance_sheet/part.parquet",
            ],
            "core_factors": sorted(r578.FACTOR_DIRECTIONS),
            "factor_directions": dict(sorted(r578.FACTOR_DIRECTIONS.items())),
            "cash_quality_residual_weight": 0.25,
            "variants": [
                {
                    "name": CONTROL,
                    "dataset_id": DATASET_V9,
                    "role": "exact R811A v9 static13_cq control",
                },
                {
                    "name": STRICT_PAST,
                    "dataset_id": DATASET_V9,
                    "role": "R775 equal blend with strict-past 252-observation v9 macro gate",
                    "source_score": axis.CANDIDATE,
                },
                {
                    "name": TURNOVER,
                    "dataset_id": DATASET_V9,
                    "role": "v9 static13_cq plus high-direction asset_turnover_ttm rank",
                    "factor": TURNOVER_FIELD,
                    "direction": "high",
                    "weight": TURNOVER_WEIGHT,
                    "null_policy": f"preserve {CONTROL} score when factor rank is null",
                },
            ],
            "windows": {
                window: {
                    "start": r811a._window_bounds(window)[0].isoformat(),
                    "end": r811a._window_bounds(window)[1].isoformat(),
                }
                for window in WINDOWS
            },
            "runtime_code_binding": runtime_binding,
            "formal_run_grid": {
                "formal_runs": 36,
                "cells": [
                    {"window": window, "cost": cost}
                    for window, cost in formal_cells()
                ],
            },
            "prepared_matrix_binding": {
                "windows": prepared["prepared_matrix"],
                "score_binding": prepared["score_binding"],
                "kline_details": kline_details,
            },
            "standard_validation": standard_validation_declaration(),
        },
        "sample": {
            "start": START.isoformat(),
            "end": END.isoformat(),
            "symbols": 283,
            "windows": list(WINDOWS),
            "selection_protocol": "fixed candidates; train is descriptive, validation/recent/full confirm or disclose; no parameter search",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "formal_evidence_required": True,
            "price_index_excess_benchmark": "000300.SH",
            "official_total_return_benchmark": "H00300",
            "run_grid": "3 variants x 12 window/cost cells = 36 formal runs",
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "Bind R630 membership, R809/R811A published artifacts, v9 configuration/tree, financial tables, all K-line windows, and all 21 score digests before execution.",
            "R811A static13_cq_v9_pit and R802 materialized static13_cq must agree within 1e-9 over the full warmup axis.",
            "All 36 formal runs must have saved manifests with passing lookahead and execution-timing evidence.",
            "Turnover null ranks must preserve the v9 static13_cq control exactly; no returns are read before preregistration freeze.",
        ],
        "output_policy": r811a.r714.r710.runtime.output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _schema_fixture() -> dict[str, Any]:
    placeholder = "a" * 64
    windows = {
        window: {
            "symbols": 283,
            "dates": 1,
            "rows": 283,
            "start": START.isoformat(),
            "end": END.isoformat(),
            "close_sha256": placeholder,
        }
        for window in WINDOWS
    }
    fixture: dict[str, Any] = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "schema-only fixture",
        "hypothesis": "schema-only fixture",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": placeholder,
        "data_source": "project",
        "input_hashes": {},
        "parameters": {
            "portfolio_binding_required": True,
            "plan": PLAN,
            "test_file": TEST_FILE,
            "trial_family_id": TRIAL_FAMILY_ID,
            "windows": {
                window: {"start": START.isoformat(), "end": END.isoformat()}
                for window in WINDOWS
            },
            "runtime_code_binding": {
                "code_sha256": placeholder,
                "files": {
                    path: placeholder
                    for path in (
                        "backtest/engine.py",
                        "backtest/strategy.py",
                        "backtest/matrix.py",
                        "strategy/engine.py",
                        "strategy/scoring.py",
                    )
                },
            },
            "variants": [{"name": name, "dataset_id": DATASET_V9} for name in VARIANTS],
            "prepared_matrix_binding": {
                "windows": windows,
                "score_binding": {
                    window: {variant: placeholder for variant in SCORE_FIELDS}
                    for window in WINDOWS
                },
            },
            "standard_validation": standard_validation_declaration(),
        },
        "sample": {"start": START.isoformat(), "end": END.isoformat(), "symbols": 283},
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {"portfolio_binding_required": True},
        "falsification_checks": ["schema-only"],
        "output_policy": {"active_version": None},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    fixture["input_hashes"] = {
        "runtime_code_sha256": placeholder,
        "kline_tree_full": placeholder,
        **{f"kline_tree_{window}": placeholder for window in WINDOWS if window != "full"},
    }
    for window in WINDOWS:
        fixture["input_hashes"].update(
            {
                f"prepared_matrix_{window}_symbols": "283",
                f"prepared_matrix_{window}_dates": "1",
                f"prepared_matrix_{window}_rows": "283",
                f"prepared_matrix_{window}_close_sha256": placeholder,
                **{
                    f"prepared_matrix_{window}_{variant}": placeholder
                    for variant in SCORE_FIELDS
                },
            }
        )
    return ResearchPreregistration.model_validate(fixture).model_dump(mode="json")


def design_check() -> dict[str, Any]:
    cells = formal_cells()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "prefix": PREFIX,
        "runner": RUNNER,
        "dataset_id": DATASET_V9,
        "coverage_start": COVERAGE_START.isoformat(),
        "start": START.isoformat(),
        "end": END.isoformat(),
        "fixed_symbols": 283,
        "variants": list(VARIANTS),
        "windows": list(WINDOWS),
        "cells_per_variant": len(cells),
        "formal_runs": len(VARIANTS) * len(cells),
        "trial_family_id": TRIAL_FAMILY_ID,
        "standard_validation": standard_validation_declaration(),
        "return_free": True,
        "data_written": False,
    }


def schema_preflight() -> dict[str, Any]:
    payload = _schema_fixture()
    return {
        "research_id": payload["research_id"],
        "schema_valid": True,
        "input_hash_count": len(payload["input_hashes"]),
        "score_binding_count": sum(
            len(values)
            for values in payload["parameters"]["prepared_matrix_binding"][
                "score_binding"
            ].values()
        ),
        "formal_runs": len(VARIANTS) * len(formal_cells()),
        "data_read": False,
        "data_written": False,
    }


def _window_bounds(window: str) -> tuple[date, date]:
    return _r811a_module()._window_bounds(window)


def _prepare_research_loaded(preflight: Mapping[str, Any]) -> dict[str, Any]:
    data = dict(preflight["base_data"])
    prepared = _prepare_windows(data, preflight["scores"])
    return {**data, **prepared}


def _prepared_for_config(loaded: Mapping[str, Any], window: str, config: Any) -> Any:
    r811a = _r811a_module()
    service = loaded["service"]
    base = loaded["prepared_by_window"][window]
    signature = service._matrix_prepare_signature(config)
    if base.signature == signature:
        return base
    prepared = service.prepare_matrix_optimization(
        [config], market_data_override=base.market_data
    )
    prepared = loaded["p5"]._extend_prepared_with_panel(
        prepared, loaded["score_panel"], list(SCORE_FIELDS)
    )
    if prepared.signature != signature:
        raise RuntimeError(f"R814:{window}: prepared matrix signature mismatch")
    preview = r811a.r714.r630._prepared_preview(prepared)
    base_preview = r811a.r714.r630._prepared_preview(base)
    for field in (
        "symbols",
        "dates",
        "rows",
        "start",
        "end",
        "close_sha256",
        "symbols_sha256",
        "dates_sha256",
    ):
        if preview[field] != base_preview[field]:
            raise RuntimeError(f"R814:{window}: prepared matrix {field} changed")
    for field in SCORE_FIELDS:
        actual = r811a.r714.r630.array_digest(prepared.market_data.fields[field])
        if actual != loaded["score_binding"][window][field]:
            raise RuntimeError(f"R814:{window}: score binding changed for {field}")
    return prepared


def run_formal_cells(
    loaded: Mapping[str, Any], benchmarks: Mapping[str, Mapping[str, float]]
) -> dict[tuple[str, str, str], dict[str, Any]]:
    from app.factor_research.evidence_guard import require_formal_evidence

    r811a = _r811a_module()
    service = loaded["service"]
    runs: dict[tuple[str, str, str], dict[str, Any]] = {}
    prepared_cache: dict[tuple[str, tuple[Any, ...]], Any] = {}
    for variant in VARIANTS:
        for window, cost in formal_cells():
            start, end = _window_bounds(window)
            config = r811a._build_formal_config(loaded, window, cost, variant)
            label = f"R814:{variant}:{window}:{cost}"
            signature = service._matrix_prepare_signature(config)
            cache_key = (window, signature)
            if cache_key not in prepared_cache:
                prepared_cache[cache_key] = _prepared_for_config(loaded, window, config)
            result = service.run_with_evidence(config, prepared=prepared_cache[cache_key])
            evidence = require_formal_evidence(
                result, label=label, data_dir=ROOT / "data"
            )
            if result.error:
                raise RuntimeError(f"{label}: {result.error}")
            status = evidence["formal_status"]
            manifest_path = ROOT / "data" / status["manifest_path"]
            manifest_sha = sha256(manifest_path)
            if manifest_sha != status["manifest_sha256"]:
                raise RuntimeError(f"{label}: formal manifest SHA-256 changed")
            trades = r811a._as_trades(result, service)
            curve = list(result.equity_curve)
            profiles = {
                "000300.SH": r651._performance_profile(
                    curve,
                    trades,
                    benchmarks["price_index_returns"],
                    start=start,
                    end=end,
                ),
                "H00300": r651._performance_profile(
                    curve,
                    trades,
                    benchmarks["official_total_return_returns"],
                    start=start,
                    end=end,
                ),
            }
            profiles["000300.SH"]["benchmark"] = "price_index_excess"
            profiles["H00300"]["benchmark"] = "official_total_return_excess"
            runs[(variant, window, cost)] = {
                "run_id": status["run_id"],
                "variant": variant,
                "window": window,
                "cost": cost,
                "formal_evidence": {
                    "schema_version": 2,
                    "persistence": "saved",
                    "lookahead": "passed",
                    "execution_timing": "passed",
                    "manifest_path": status["manifest_path"],
                    "manifest_sha256": manifest_sha,
                },
                "stats": loaded["p5"]._select_stats(result.stats),
                "trade_count": len(trades),
                "profile": profiles,
                "curve": curve,
                "trades": trades,
            }
    if len(runs) != 36 or len({row["run_id"] for row in runs.values()}) != 36:
        raise RuntimeError("R814 formal run grid is incomplete or has duplicate run ids")
    return runs


def _numeric_delta(left: Mapping[str, Any], right: Mapping[str, Any]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key in sorted(set(left) | set(right)):
        first, second = left.get(key), right.get(key)
        if (
            isinstance(first, (int, float))
            and not isinstance(first, bool)
            and isinstance(second, (int, float))
            and not isinstance(second, bool)
        ):
            output[key] = float(second) - float(first)
        elif isinstance(first, dict) and isinstance(second, dict):
            output[key] = _numeric_delta(first, second)
    return output


def build_pair_deltas(
    runs: Mapping[tuple[str, str, str], Mapping[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    comparisons = {
        f"{STRICT_PAST} minus {CONTROL}": (STRICT_PAST, CONTROL),
        f"{TURNOVER} minus {CONTROL}": (TURNOVER, CONTROL),
    }
    output: dict[str, list[dict[str, Any]]] = {}
    for label, (candidate, baseline) in comparisons.items():
        rows = []
        for window, cost in formal_cells():
            base_run = runs[(baseline, window, cost)]
            candidate_run = runs[(candidate, window, cost)]
            rows.append(
                {
                    "window": window,
                    "cost": cost,
                    "comparison": label,
                    "delta": _numeric_delta(base_run["profile"], candidate_run["profile"]),
                }
            )
        output[label] = rows
    return output


def _series_map(frame: pl.DataFrame) -> dict[str, float]:
    ordered = frame.filter(pl.col("close").is_not_null() & (pl.col("close") > 0)).sort("date")
    dates = [str(value)[:10] for value in ordered["date"].to_list()]
    closes = [float(value) for value in ordered["close"].to_list()]
    return {
        dates[index]: closes[index] / closes[index - 1] - 1.0
        for index in range(1, len(dates))
    }


def benchmark_returns(service: Any) -> dict[str, Any]:
    frame = service.engine.repo.get_index_daily(
        "000300.SH", START, END, columns=["date", "close"]
    )
    price_returns = _series_map(frame)
    if not price_returns:
        raise ValueError("000300.SH price index returns are unavailable")
    r798 = _r811a_module()._import_r798()
    snapshot = r798.load_snapshot()
    official = r798.official_returns(price_returns, snapshot["close_by_date"], START.isoformat())
    return {
        "price_index_returns": price_returns,
        "official_total_return_returns": official,
        "official_snapshot_sha256": snapshot["sha256"],
    }


def _trial_p_value(run: Mapping[str, Any], benchmark: Mapping[str, float]) -> float:
    start, end = START, END
    aligned = r651._aligned_series(run["curve"], benchmark, start=start, end=end)
    excess = np.asarray(aligned["excess"], dtype=np.float64)
    if excess.size < 3:
        return 1.0
    from app.backtest import stats_v2

    nw = stats_v2.newey_west_t(excess.tolist(), lag=20)
    if nw is None:
        return 1.0
    return float(min(1.0, max(0.0, 1.0 - NormalDist().cdf(float(nw[0])))))


def _run_gbm_validation(
    scores: pl.DataFrame, industries: Mapping[str, str]
) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    from app.backtest import synthetic_gbm as synth_gbm

    dates = tuple(sorted(day for day in scores["date"].unique().to_list() if day >= date(2024, 1, 2)))
    symbols = tuple(sorted(str(value) for value in scores["symbol"].unique().to_list()))[:GBM_ASSET_COUNT]
    target_dates = dates[:GBM_EVALUATION_DAYS]
    if len(target_dates) != GBM_EVALUATION_DAYS or len(symbols) != GBM_ASSET_COUNT:
        raise ValueError("R814 GBM input does not cover its frozen date/asset dimensions")
    subset = scores.filter(
        pl.col("date").is_in(list(target_dates)) & pl.col("symbol").is_in(list(symbols))
    )
    lookup = {
        (str(row["symbol"]), row["date"]): float(row[STRICT_PAST])
        for row in subset.iter_rows(named=True)
        if row[STRICT_PAST] is not None and math.isfinite(float(row[STRICT_PAST]))
    }
    score_matrix = np.full((GBM_EVALUATION_DAYS, GBM_ASSET_COUNT), 50.0, dtype=np.float32)
    for day_index, day in enumerate(target_dates):
        values = np.asarray([lookup.get((symbol, day), np.nan) for symbol in symbols])
        valid = np.isfinite(values)
        if valid.any():
            order = np.argsort(values[valid], kind="stable")
            indices = np.flatnonzero(valid)[order]
            ranks = np.zeros(GBM_ASSET_COUNT, dtype=np.float64)
            ranks[indices] = np.linspace(1.0, 100.0, len(indices))
            score_matrix[day_index] = ranks.astype(np.float32)

    selected_industries = {
        symbol: str(industries.get(symbol, "unknown")) for symbol in symbols
    }
    grouped: dict[int, list[dict[str, Any]]] = {
        path_id: [] for path_id in range(GBM_PATH_COUNT)
    }
    for path_id in range(GBM_PATH_COUNT):
        for scenario in synth_gbm.SCENARIOS:
            for beta in GBM_BETAS:
                output = synth_gbm.run_fixed_score_path(
                    synth_gbm.SyntheticPathSpec(scenario, beta, path_id),
                    scores=score_matrix,
                    asset_count=GBM_ASSET_COUNT,
                    evaluation_days=GBM_EVALUATION_DAYS,
                    max_positions=MAX_POSITIONS,
                    max_hold_days=MAX_HOLD_DAYS,
                    symbols=list(symbols),
                    industries=selected_industries,
                    cost_multipliers=GBM_COSTS,
                )
                grouped[path_id].extend(output["observations"])
    paths = [{"path_id": path_id, "observations": rows} for path_id, rows in grouped.items()]
    replay_spec = synth_gbm.SyntheticPathSpec("neutral", 0.0, 0)
    replay_args = {
        "scores": score_matrix,
        "asset_count": GBM_ASSET_COUNT,
        "evaluation_days": GBM_EVALUATION_DAYS,
        "max_positions": MAX_POSITIONS,
        "max_hold_days": MAX_HOLD_DAYS,
        "symbols": list(symbols),
        "industries": selected_industries,
        "cost_multipliers": GBM_COSTS,
    }
    replay_a = synth_gbm.run_fixed_score_path(replay_spec, **replay_args)
    replay_b = synth_gbm.run_fixed_score_path(replay_spec, **replay_args)
    summary = summarize_gbm_paths(
        paths,
        path_count=GBM_PATH_COUNT,
        scenarios=set(synth_gbm.SCENARIOS),
        costs=GBM_COSTS,
        deterministic_replay=replay_a == replay_b,
    )
    if summary.get("path_count") != GBM_PATH_COUNT or summary.get("deterministic_replay") is not True:
        raise RuntimeError("R814 GBM validation did not meet path-count/replay requirements")
    with tempfile.TemporaryDirectory(prefix="r814_gbm_") as temporary:
        directory = Path(temporary)
        distribution = plot_gbm_distribution(
            summary["summary"], directory / f"{PREFIX}_gbm_distribution.png"
        )
        constraints_plot = plot_gbm_constraints(
            summary["cost_summary"], directory / f"{PREFIX}_gbm_constraints.png"
        )
        artifacts = [
            {"kind": "gbm_distribution", "path": distribution.name, "sha256": sha256(distribution)},
            {"kind": "gbm_constraints", "path": constraints_plot.name, "sha256": sha256(constraints_plot)},
        ]
        attachments = [
            (distribution.name, distribution.read_bytes()),
            (constraints_plot.name, constraints_plot.read_bytes()),
        ]
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": "Strict-past R775 plus one fixed 0.05 turnover blend; no parameter search.",
    }
    receipt = build_standard_validation_receipt(summary, parameter_mc, artifacts=artifacts)
    constraints = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if constraints["pass"] is not True:
        raise RuntimeError(f"R814 standard validation constraints failed: {constraints['errors']}")
    return {"receipt": receipt, "constraints": constraints, "gbm_run": {"summary": summary}}, attachments


def _result_paths() -> list[Path]:
    return [
        RESULT,
        RESULT.with_name(RESULT.name + ".sha256"),
        RESULT_MARKDOWN,
        RESULT_MARKDOWN.with_name(RESULT_MARKDOWN.name + ".sha256"),
        ATTEMPT,
    ]


def pre_run_guard(
    prereg_path: Path,
    frozen: Mapping[str, Any],
    current: Mapping[str, Any],
    *,
    verify_push: Callable[[Path, str], None] = verify_git_push,
) -> str:
    digest = verify_sidecar(prereg_path)
    comparable = json.loads(json.dumps(current, ensure_ascii=False))
    comparable["created_at"] = frozen["created_at"]
    if comparable != dict(frozen):
        raise ValueError("R814 preregistration binding drift")
    existing = [path for path in _result_paths() if path.exists()]
    if existing:
        raise FileExistsError(f"R814 result artifacts already exist: {existing}")
    verify_push(prereg_path, digest)
    return digest


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    path = root / RESEARCH_PREREGISTRATION
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(f"R814 preregistration is immutable: {path}")
    payload = preregistration_payload(root)
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    sidecar.write_text(f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii")
    return path


def _render_report(metrics: Mapping[str, Any]) -> str:
    lines = [
        "# R814 v9 strict-past R775 与 asset turnover 正式比较",
        "",
        f"固定比较 `{STRICT_PAST}` − `{CONTROL}` 与 `{TURNOVER}` − `{CONTROL}`。",
        "所有收益差异按冻结的 R630 283 股池、项目正式回测证据及固定运行网格披露。",
        "",
        "## 基准口径",
        "",
        "同时报告 `000300.SH` 的 `price_index_excess` 和官方 `H00300` 全收益超额。",
        "价格指数超额不代表全收益超额。完整 36 个 run manifest 哈希见结果 JSON。",
        "",
        "## 验证与限制",
        "",
        f"- GBM：{metrics['standard_validation']['gbm']['path_count']} paths；约束通过：{metrics['standard_validation_check']['pass']}",
        *[f"- {limit}" for limit in LIMITS],
        "",
    ]
    return "\n".join(lines)


def run(*, verify_push: Callable[[Path, str], None] = verify_git_push) -> Any:
    r811a = _r811a_module()
    if not PREREG.is_file():
        raise FileNotFoundError("R814 frozen preregistration is required before --run")
    frozen = json.loads(PREREG.read_bytes())
    current = preregistration_payload()
    prereg_sha = pre_run_guard(PREREG, frozen, current, verify_push=verify_push)
    preflight = score_preflight()
    loaded = _prepare_research_loaded(preflight)
    benchmark = benchmark_returns(loaded["service"])
    runs = run_formal_cells(loaded, benchmark)
    pair_deltas = build_pair_deltas(runs)
    gbm, attachments = _run_gbm_validation(
        preflight["scores"], loaded["runtime_fixed"]["industries"]
    )
    trial_window = {
        "start": START.isoformat(),
        "end": END.isoformat(),
        "validation_start": str(r811a.r714.r710.runtime.OUTER_WINDOWS["validation"][0]),
        "validation_end": str(r811a.r714.r710.runtime.OUTER_WINDOWS["validation"][1]),
        "windows": list(WINDOWS),
        "costs": ["2x", "3x", "5x"],
    }
    registry = TrialRegistry(ROOT / "data")
    registrations = {
        variant: registry.register(
            trial_family=TRIAL_FAMILY_ID,
            candidate=variant,
            horizon=MAX_HOLD_DAYS,
            window=trial_window,
            seed=TRIAL_SEED,
            preregistration_sha256=prereg_sha,
        )
        for variant in (STRICT_PAST, TURNOVER)
    }
    metrics: dict[str, Any] = {
        "variant_names": list(VARIANTS),
        "input_diagnostics": preflight["input_diagnostics"],
        "score_binding": loaded["score_binding"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "benchmark_sources": {
            "price_index": "000300.SH",
            "price_index_excess_label": "price_index_excess",
            "official_total_return_index": "H00300",
            "official_snapshot_sha256": benchmark["official_snapshot_sha256"],
        },
        "runs": [
            {key: value for key, value in row.items() if key not in {"curve", "trades"}}
            for row in runs.values()
        ],
        "comparison_deltas": pair_deltas,
        "trial_registrations": {
            key: value.__dict__ for key, value in registrations.items()
        },
        "standard_validation": gbm["receipt"],
        "standard_validation_check": gbm["constraints"],
    }
    primary = {
        **runs[(STRICT_PAST, "full", "2x")]["formal_evidence"],
        "runs": [row["formal_evidence"] for row in runs.values()],
    }
    result = ResearchResultEnvelope(
        schema_version=1,
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=prereg_sha,
        generated_at=datetime.now().astimezone(),
        conclusion="inconclusive",
        metrics=metrics,
        gate_results={
            "formal_run_count": len(runs),
            "expected_formal_run_count": 36,
            "formal_evidence_all_passed": True,
            "standard_validation_passed": gbm["constraints"]["pass"],
            "control_equivalence_passed": True,
            "active_version": None,
        },
        source_result_hashes=[
            frozen["input_hashes"]["source_r630_result_sha256"],
            frozen["input_hashes"]["source_r809_result_sha256"],
            frozen["input_hashes"]["source_r811a_result_sha256"],
        ],
        formal_evidence=primary,
        known_limits=LIMITS,
        negative_knowledge=[
            "No candidate is selected or promoted by this comparison; validation and recent metrics remain confirmatory/disclosure only."
        ],
        output_policy=r811a.r714.r710.runtime.output_policy(),
    )
    publication = r811a.r714.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=_render_report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )
    trial_entries = []
    for variant, registration in registrations.items():
        primary_run = runs[(variant, "full", "2x")]
        trial_entries.append(
            {
                "trial_id": registration.trial_id,
                "p_value": _trial_p_value(
                    primary_run, benchmark["official_total_return_returns"]
                ),
                "result_sha256": publication.result_sha256,
            }
        )
    registry_result = registry.record_results(
        trial_entries, trial_family=TRIAL_FAMILY_ID
    )
    family_closure = registry.close_family(TRIAL_FAMILY_ID)
    return {
        "publication": publication,
        "registry_result": registry_result,
        "family_closure": family_closure,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        result: Any = design_check()
    elif args.schema_preflight:
        result = schema_preflight()
    elif args.freeze_preregistration:
        result = {"preregistration_path": str(freeze_preregistration())}
    elif args.preflight:
        report = score_preflight()
        prepared = _prepare_windows(report["base_data"], report["scores"])
        result = {
            "research_id": RESEARCH_ID,
            "input_diagnostics": report["input_diagnostics"],
            "score_binding": prepared["score_binding"],
            "prepared_matrix": prepared["prepared_matrix"],
            "return_metrics_computed": False,
        }
    else:
        result = run()
    if hasattr(result, "__dict__"):
        result = result.__dict__
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, default=str, indent=2))


if __name__ == "__main__":
    main()
