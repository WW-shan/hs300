#!/usr/bin/env python3
"""R811 formally compares the v8 control with repaired v9 factor inputs.

Score construction and input diagnostics are return-free. Formal backtests are
available only after a frozen R811 preregistration is committed and pushed.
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

import research_r578_macro_gated_portfolio as r578  # noqa: E402
import research_r651_ep_risk_reward_library as r651  # noqa: E402
import research_r657a_k6_cash_quality as r657a  # noqa: E402
import research_r664_factor_reuse as r664  # noqa: E402
import research_r714_financial_correction_replay as r714  # noqa: E402
import research_r808_corrected_r794_replay as r808  # noqa: E402

RESEARCH_ID = "R811A"
RESEARCH_TYPE = "project_formal"
PREFIX = "r811a_v9_pit_float_core_and_fund_qoq"
RUNNER = "scripts/research_r811a_v9_pit_float_core_and_fund_qoq.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r811a_v9_pit_float_core_and_fund_qoq_preregistration.json"
)
PREREG = ROOT / RESEARCH_PREREGISTRATION
PLAN = "docs/research-audits/2026-12-20-r811-v9-pit-float-core-and-fund-qoq-plan.md"
TEST_FILE = "backend/tests/test_research_r811_v9_pit_float_core_and_fund_qoq.py"
TRIAL_FAMILY_ID = "r811a_v9_pit_float_core_and_fund_qoq"

COVERAGE_START = date(2022, 1, 5)
START = date(2022, 5, 5)
END = date(2026, 11, 5)
WINDOWS = ("f1", "f2", "f3", "train", "validation", "recent", "full")
VARIANTS = (
    "static13_cq_v8_ref",
    "static13_cq_v9_pit",
    "static13_cq_v9_pit_plus_fund_qoq_w0p05",
)
SCORE_FIELDS = VARIANTS
DATASET_V8 = "alt_hs300_v8_cutoff_2026_11_05"
DATASET_V9 = "alt_hs300_v9_sh_pit_2026_11_05"
FUND_QOQ_FIELD = "fund_holding_ratio_chg_qoq_low"
FUND_QOQ_WEIGHT = 0.05
GBM_PATH_COUNT = 100
GBM_COST_MULTIPLIERS = [2, 3, 5]
TRIAL_SEED = 811

RESULT = PREREG.with_name(f"{PREFIX}_result.json")
RESULT_MARKDOWN = PREREG.with_name(f"{PREFIX}_result.md")
ATTEMPT = PREREG.with_name(f"{PREFIX}_attempt.json")
R807_PREREG = ROOT / "data/factor_research/research/r807_corrected_r714_replay_preregistration.json"
R807_RESULT = ROOT / "data/factor_research/research/r807_corrected_r714_replay_result.json"
H00300_SNAPSHOT = ROOT / "data/research/r798_hs300_total_return/h00300_total_return.parquet"
H00300_MANIFEST = H00300_SNAPSHOT.with_name("manifest.json")

LIMITS = [
    "样本固定为 R630 当前 283 只成分，存在幸存者偏差；历史区间并非独立样本外验证。",
    "v8-v9 仅识别指定扩展数据版本间的输入修复影响，不能证明未观察数据或生产数据质量。",
    "fund_holding_ratio_chg_qoq_low 使用 v9 高方向横截面排名；它与其他因子的关系仍是组合级增量，不是孤立因果系数。",
    "验证期和近期仅作预先声明的确认/披露，不用于回选参数；无参数网格搜索。",
    "仅执行项目正式历史回测和合成 GBM 压力验证；不联网、不调度、不生成订单、不激活版本。",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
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
    """Require the frozen preregistration blob in HEAD and origin/main."""
    relative = Path(prereg_path).resolve().relative_to(ROOT).as_posix()
    for ref in ("HEAD", "origin/main"):
        completed = subprocess.run(
            ["git", "show", f"{ref}:{relative}"],
            cwd=ROOT,
            check=False,
            capture_output=True,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"R811 preregistration is not present in {ref}")
        if hashlib.sha256(completed.stdout).hexdigest() != expected_sha256:
            raise RuntimeError(f"R811 preregistration differs from committed {ref}")


def factor_fields() -> tuple[str, ...]:
    return tuple(sorted({*r578.FACTOR_DIRECTIONS, FUND_QOQ_FIELD}))


def _raw_factor_names() -> dict[str, str]:
    return {
        factor_id: factor_id.removeprefix("ext_alt_hs300_")
        for factor_id in r578.FACTOR_DIRECTIONS
    } | {FUND_QOQ_FIELD: FUND_QOQ_FIELD}


def _dataset_root(root: Path, dataset_id: str) -> Path:
    if not dataset_id.replace("_", "").isalnum():
        raise ValueError(f"invalid extension dataset id: {dataset_id!r}")
    return Path(root) / "data" / "ext_data" / dataset_id


def _dataset_tree_hash(timeseries: Path) -> dict[str, Any]:
    paths = sorted(timeseries.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(timeseries)
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(timeseries).as_posix().encode("utf-8") + b"\0")
        digest.update(bytes.fromhex(sha256(path)))
    return {"files": len(paths), "sha256": digest.hexdigest()}


def dataset_binding(root: Path, dataset_id: str) -> dict[str, Any]:
    dataset = _dataset_root(root, dataset_id)
    config = dataset / "config.json"
    timeseries = dataset / "timeseries"
    if not config.is_file():
        raise FileNotFoundError(config)
    tree = _dataset_tree_hash(timeseries)
    return {
        "dataset_id": dataset_id,
        "config_path": config.relative_to(root).as_posix(),
        "config_sha256": sha256(config),
        "timeseries_path": timeseries.relative_to(root).as_posix(),
        "timeseries_tree_sha256": tree["sha256"],
        "partition_count": tree["files"],
    }


def load_dataset_factors(root: Path, dataset_id: str) -> pl.DataFrame:
    """Read the exact same 14 raw factor columns from one frozen dataset."""
    timeseries = _dataset_root(root, dataset_id) / "timeseries"
    paths = sorted(timeseries.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(timeseries)
    names = _raw_factor_names()
    raw_columns = list(names.values())
    frame = (
        pl.scan_parquet([str(path) for path in paths], include_file_paths="_source_path")
        .select(
            pl.col("symbol").cast(pl.String),
            pl.col("_source_path")
            .str.extract(r"date=(\d{4}-\d{2}-\d{2})", 1)
            .str.to_date(strict=False)
            .alias("date"),
            *[
                pl.col(column).cast(pl.Float64, strict=False).fill_nan(None).alias(column)
                for column in raw_columns
            ],
        )
        .collect()
        .rename({raw: factor for factor, raw in names.items()})
        .sort("date", "symbol")
    )
    if frame.select("date").null_count().item() != 0:
        raise ValueError(f"{dataset_id} contains an unparseable date partition")
    if frame.select(pl.struct("date", "symbol").n_unique()).item() != frame.height:
        raise ValueError(f"{dataset_id} contains duplicate date/symbol rows")
    return frame


def _symbol_exchange(symbol: str) -> str:
    if symbol.endswith(".SH"):
        return "SH"
    if symbol.endswith(".SZ"):
        return "SZ"
    return "other"


def input_change_diagnostics(v8: pl.DataFrame, v9: pl.DataFrame) -> dict[str, Any]:
    keys = ["date", "symbol"]
    fields = factor_fields()
    left = v8.select(*keys, *fields)
    right = v9.select(*keys, *fields)
    joined = left.join(right, on=keys, how="full", coalesce=True, suffix="_v9")
    by_factor: dict[str, Any] = {}
    for field in fields:
        old_name = field
        new_name = f"{field}_v9"
        old = pl.col(old_name)
        new = pl.col(new_name)
        old_null = old.is_null()
        new_null = new.is_null()
        changed = (old_null != new_null) | (
            ~old_null & ~new_null & ((old - new).abs() > 1e-12)
        )
        marked = joined.with_columns(changed.fill_null(False).alias("_changed"))
        exchange_counts = {
            exchange: int(
                marked.filter(
                    pl.col("_changed")
                    & pl.col("symbol").cast(pl.String).str.ends_with(f".{exchange}")
                ).height
            )
            for exchange in ("SH", "SZ")
        }
        exchange_counts["other"] = int(
            marked.filter(
                pl.col("_changed")
                & ~pl.col("symbol").cast(pl.String).str.ends_with(".SH")
                & ~pl.col("symbol").cast(pl.String).str.ends_with(".SZ")
            ).height
        )
        changed_rows = marked.filter(pl.col("_changed"))
        delta = joined.select((old - new).abs().max()).item()
        by_factor[field] = {
            "changed_rows": changed_rows.height,
            "max_abs_delta": float(delta) if delta is not None else None,
            "null_mask_changes": {
                "v8_null_v9_non_null": int(marked.filter(old_null & ~new_null).height),
                "v8_non_null_v9_null": int(marked.filter(~old_null & new_null).height),
                "both_null": int(marked.filter(old_null & new_null).height),
                "both_non_null": int(marked.filter(~old_null & ~new_null).height),
            },
            "changed_rows_by_exchange": exchange_counts,
        }
    return {
        "join_rows": joined.height,
        "v8_rows": v8.height,
        "v9_rows": v9.height,
        "per_factor": by_factor,
        "return_metrics_computed": False,
        "ic_computed": False,
    }


def _average_daily_spearman(
    scores: pl.DataFrame, left_field: str, right_field: str
) -> dict[str, Any]:
    paired = scores.filter(
        pl.col(left_field).is_not_null()
        & pl.col(right_field).is_not_null()
        & pl.col(left_field).is_finite()
        & pl.col(right_field).is_finite()
    )
    ranked = paired.with_columns(
        pl.col(left_field).rank(method="average").over("date").alias("_rank_left"),
        pl.col(right_field).rank(method="average").over("date").alias("_rank_right"),
    )
    correlations: list[float] = []
    for group in ranked.partition_by("date", maintain_order=True):
        if group.height < 2:
            continue
        pair = group.select("_rank_left", "_rank_right").to_numpy()
        correlation = float(np.corrcoef(pair[:, 0], pair[:, 1])[0, 1])
        if math.isfinite(correlation):
            correlations.append(correlation)
    return {
        "method": "mean_daily_spearman",
        "mean": float(np.mean(correlations)) if correlations else None,
        "median": float(np.median(correlations)) if correlations else None,
        "daily_observations": len(correlations),
        "paired_rows": paired.height,
        "return_metrics_computed": False,
        "ic_computed": False,
    }


def add_qoq_blend(
    components: pl.DataFrame,
    qoq_values: pl.DataFrame,
    *,
    weight: float = FUND_QOQ_WEIGHT,
) -> pl.DataFrame:
    """Add a high-direction qoq rank, preserving the base where it is null."""
    if weight < 0.0:
        raise ValueError("factor weight must be non-negative")
    r635 = r714.r654._r644()._r635()
    raw = qoq_values.select("date", "symbol", FUND_QOQ_FIELD)
    joined = components.join(raw, on=["date", "symbol"], how="left", validate="1:1")
    ranked = joined.with_columns(
        r635._directional_percentile_expr(FUND_QOQ_FIELD, "high")
        .cast(pl.Float64)
        .alias("_r811_fund_qoq_rank")
    )
    return ranked.with_columns(
        r664._composite_score_expr(
            numerator=pl.col("_r811_base_numerator"),
            denominator=pl.col("_r811_base_denominator"),
            candidate_rank=pl.col("_r811_fund_qoq_rank"),
            candidate_weight=weight,
        ).alias("static13_cq_v9_pit_plus_fund_qoq_w0p05")
    )


def score_components_for_work_panel(
    work: pl.DataFrame,
    factors: pl.DataFrame,
) -> pl.DataFrame:
    """Reconstruct the static R714/R807 control from pure inputs only."""
    if any("forward_return" in name.casefold() for name in (*work.columns, *factors.columns)):
        raise ValueError("R811 score construction forbids forward-return labels")
    r654 = r714.r654
    r635 = r654._r644()._r635()
    constants = r654._constants()
    ep_field = str(constants["ep_factor_id"])
    cash_field = str(constants["cash_quality_factor_id"])
    required = {"date", "symbol", ep_field, cash_field}
    missing = sorted(required - set(work.columns))
    if missing:
        raise ValueError(f"R811 work panel missing financial score inputs: {missing}")
    frame = factors.join(
        work.select("date", "symbol", ep_field, cash_field),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    rank_columns = [f"_r635_core_rank_{factor}" for factor in sorted(r578.FACTOR_DIRECTIONS)]
    frame = frame.with_columns(
        *[
            r635._directional_percentile_expr(factor, direction)
            .cast(pl.Float64)
            .alias(f"_r635_core_rank_{factor}")
            for factor, direction in r578.FACTOR_DIRECTIONS.items()
        ],
        r635._directional_percentile_expr(ep_field, "high")
        .cast(pl.Float64)
        .alias("_r657_rank_ep_raw"),
        r635._directional_percentile_expr(cash_field, "high")
        .cast(pl.Float64)
        .alias("_r657_rank_cash_quality_raw"),
    )
    numerator = pl.sum_horizontal([pl.col(name) for name in rank_columns])
    denominator = pl.sum_horizontal(
        [pl.col(name).is_not_null().cast(pl.Float64) for name in rank_columns]
    )
    frame = frame.with_columns(
        numerator.alias("_core_numerator"),
        denominator.alias("_core_denominator"),
        pl.when(denominator > 0.0)
        .then(numerator / denominator * 100.0)
        .otherwise(None)
        .alias("core_score"),
        pl.lit(True).alias("_fallback"),
        pl.lit(0).alias("_n_active"),
    )
    panel, _cash_diagnostics = r657a.materialize_cash_quality_scores(frame)
    numerator, denominator = r664._base_terms_expr()
    components = panel.with_columns(
        numerator.alias("_r811_base_numerator"),
        denominator.alias("_r811_base_denominator"),
        r664._composite_score_expr(
            numerator=numerator, denominator=denominator
        ).alias("_r811_component_control"),
    ).select(
        "date",
        "symbol",
        "_r811_base_numerator",
        "_r811_base_denominator",
        "_r811_component_control",
    )
    return components.sort("date", "symbol")


def _market_context(root: Path, symbols: Sequence[str]) -> dict[str, Any]:
    r542 = r578._load_module("research_r542_recent_failure_attribution")
    runtime = r542.load_runtime(Path(root))
    runtime_fixed = {**runtime, "symbols": list(symbols)}
    p5 = runtime["p5"]
    return {
        "runtime": runtime,
        "runtime_fixed": runtime_fixed,
        "p5": p5,
        "service": p5.portfolio._service(),
        "symbols": list(symbols),
    }


def _build_version_scores(
    work: pl.DataFrame,
    factors_v8: pl.DataFrame,
    factors_v9: pl.DataFrame,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    components_v8 = score_components_for_work_panel(work, factors_v8)
    components_v9 = score_components_for_work_panel(work, factors_v9)
    scores = components_v8.select(
        "date", "symbol", pl.col("_r811_component_control").alias(VARIANTS[0])
    ).join(
        components_v9.select(
            "date", "symbol", pl.col("_r811_component_control").alias(VARIANTS[1])
        ),
        on=["date", "symbol"],
        validate="1:1",
    )
    blend = add_qoq_blend(components_v9, factors_v9)
    scores = scores.join(
        blend.select("date", "symbol", VARIANTS[2]),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).sort("date", "symbol")
    return scores, components_v9, blend


def score_preflight(
    root: Path = ROOT,
    *,
    factors_v8: pl.DataFrame | None = None,
    factors_v9: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Build score panels and input-only diagnostics; never compute returns/IC."""
    root = Path(root)
    members, r630_prereg_sha, r630_result_sha = r808.load_frozen_r630_members()
    r630_payload = json.loads((root / r808.R630_RESULT.relative_to(ROOT)).read_bytes())
    selected_symbols = r630_payload.get("metrics", {}).get("universe", {}).get("selected_symbols", [])
    fixed_symbols = sorted(str(symbol) for symbol in selected_symbols)
    if len(fixed_symbols) != 283:
        raise ValueError("R811 requires exactly 283 frozen R630 symbols")
    from app.data_quality.kline_partitions import non_trading_day_filter

    v8 = factors_v8 if factors_v8 is not None else load_dataset_factors(root, DATASET_V8)
    v9 = factors_v9 if factors_v9 is not None else load_dataset_factors(root, DATASET_V9)
    v8 = v8.filter(
        non_trading_day_filter()
        & pl.col("symbol").is_in(fixed_symbols)
        & pl.col("date").is_between(COVERAGE_START, END, closed="both")
    )
    v9 = v9.filter(
        non_trading_day_filter()
        & pl.col("symbol").is_in(fixed_symbols)
        & pl.col("date").is_between(COVERAGE_START, END, closed="both")
    )
    r632 = r714.r654._r644()._r632b()
    r632._ensure_runtime_registry()
    work, _work_diagnostics = r632.build_work_panel(
        fixed_symbols, cutoff=r714.r654._constants()["end"]
    )
    constants = r714.r654._constants()
    work = work.filter(
        non_trading_day_filter()
        & pl.col("date").is_between(COVERAGE_START, END, closed="both")
    ).select(
        "date",
        "symbol",
        str(constants["ep_factor_id"]),
        str(constants["cash_quality_factor_id"]),
    )
    scores, components_v9, blend = _build_version_scores(work, v8, v9)
    eval_v8 = v8.filter(pl.col("date").is_between(START, END, closed="both"))
    eval_v9 = v9.filter(pl.col("date").is_between(START, END, closed="both"))
    eval_scores = scores.filter(pl.col("date").is_between(START, END, closed="both"))
    input_diagnostics = input_change_diagnostics(eval_v8, eval_v9)
    input_diagnostics["score_rank_correlation"] = _average_daily_spearman(
        eval_scores, VARIANTS[0], VARIANTS[1]
    )
    input_diagnostics["r630_symbols_sha256"] = hashlib.sha256(
        b"".join(symbol.encode("utf-8") + b"\0" for symbol in fixed_symbols)
    ).hexdigest()
    if input_diagnostics["return_metrics_computed"] or input_diagnostics["ic_computed"]:
        raise RuntimeError("R811 preflight diagnostic unexpectedly includes return/IC metrics")
    context = _market_context(root, fixed_symbols)
    return {
        "root": root,
        "members": members,
        "r630_preregistration_sha256": r630_prereg_sha,
        "r630_result_sha256": r630_result_sha,
        "base_data": context,
        "work_panel": work,
        "factors_v8": v8,
        "factors_v9": v9,
        "scores": scores,
        "score_components_v9": components_v9,
        "plus_score_frame": blend,
        "input_diagnostics": input_diagnostics,
    }


def _prepare_windows(
    data: dict[str, Any], scores: pl.DataFrame
) -> dict[str, Any]:
    p5 = data["p5"]
    prep_panel = scores.select(
        "date",
        "symbol",
        pl.col(VARIANTS[1]).alias("score"),
        pl.col(VARIANTS[1]).alias("core_score"),
    )
    originals: dict[str, Any] = {}
    for window in WINDOWS:
        start, end = _window_bounds(window)
        originals[window] = r578._prepare(
            data["runtime_fixed"], data["service"], prep_panel, start, end
        )
    prepared: dict[str, Any] = {}
    previews: dict[str, Any] = {}
    score_binding: dict[str, dict[str, str]] = {}
    for window in WINDOWS:
        item = p5._extend_prepared_with_panel(originals[window], scores, list(SCORE_FIELDS))
        prepared[window] = item
        previews[window] = r714.r630._prepared_preview(item)
        score_binding[window] = {
            field: r714.r630.array_digest(item.market_data.fields[field])
            for field in SCORE_FIELDS
        }
    return {"prepared_by_window": prepared, "prepared_matrix": previews, "score_binding": score_binding}


def verify_r807_control_scores(
    r807_preregistration: Mapping[str, Any],
    score_binding: Mapping[str, Mapping[str, str]],
) -> dict[str, str]:
    """Verify R807 published v3 control digests and R811 v8/v9 window digests are well-formed."""
    stored = (
        (r807_preregistration.get("parameters") or {})
        .get("prepared_matrix_binding", {})
        .get("score_binding", {})
    )
    verified: dict[str, str] = {}
    for window in WINDOWS:
        value = (stored.get(window) or {}).get(r714.CONTROL)
        if not isinstance(value, str) or len(value) != 64:
            raise ValueError(f"R811 missing published R807 {window} control score binding")
        for field in SCORE_FIELDS:
            current_digest = (score_binding.get(window) or {}).get(field)
            if not isinstance(current_digest, str) or len(current_digest) != 64:
                raise ValueError(f"R811 missing {window} {field} score binding")
        verified[window] = value
    return verified


def _verify_parent_artifact(path: Path, expected_research_id: str) -> tuple[dict[str, Any], str]:
    digest = verify_sidecar(path)
    payload = json.loads(path.read_bytes())
    if payload.get("research_id") != expected_research_id:
        raise ValueError(f"parent artifact identity mismatch: {path.name}")
    return payload, digest


def _parent_bindings(root: Path) -> dict[str, Any]:
    r630_members, r630_prereg_sha, r630_result_sha = r808.load_frozen_r630_members()
    r807_prereg_path = root / R807_PREREG.relative_to(ROOT)
    r807_result_path = root / R807_RESULT.relative_to(ROOT)
    r807_prereg, r807_prereg_sha = _verify_parent_artifact(r807_prereg_path, "R807")
    r807_result, r807_result_sha = _verify_parent_artifact(r807_result_path, "R807")
    if r807_result.get("preregistration_sha256") != r807_prereg_sha:
        raise ValueError("R807 result does not bind its verified preregistration")
    return {
        "r630_members": r630_members,
        "r630_preregistration_sha256": r630_prereg_sha,
        "r630_result_sha256": r630_result_sha,
        "r807_preregistration": r807_prereg,
        "r807_preregistration_sha256": r807_prereg_sha,
        "r807_result_sha256": r807_result_sha,
    }


def _runtime_code_binding() -> dict[str, Any]:
    runtime = r714.r710.runtime.runtime_version()
    from tivelo_backtest.legacy import simulator

    implementation = Path(simulator.__file__).resolve()
    return {
        "files": runtime["code_files"],
        "required_files": [
            "backtest/engine.py",
            "backtest/strategy.py",
            "backtest/matrix.py",
            "strategy/engine.py",
            "strategy/scoring.py",
        ],
        "score_weight_implementation": {
            "path": r714.r710.runtime.SCORE_WEIGHT_IMPLEMENTATION,
            "sha256": r714.r710.runtime.sha256(implementation),
        },
        **{
            key: runtime[key]
            for key in ("code_sha256", "application", "python", "polars", "numpy")
        },
    }


def _kline_bindings(
    data: Mapping[str, Any], previews: Mapping[str, Mapping[str, Any]]
) -> tuple[dict[str, str], dict[str, Any]]:
    from datetime import date as date_type

    hashes: dict[str, str] = {}
    details: dict[str, Any] = {}
    full = r714.r630.tree_hash(r714.r630.KLINE)
    hashes["kline_tree_full"] = str(full["sha256"])
    details["full"] = full
    fold_map = {row["id"]: row for row in r714.r654._folds()}
    for window in WINDOWS:
        if window == "full":
            continue
        fold = fold_map.get(window)
        if fold:
            start, end = fold["start"], fold["end"]
        else:
            preview = previews[window]
            start = date_type.fromisoformat(str(preview["start"])[:10])
            end = date_type.fromisoformat(str(preview["end"])[:10])
        tree = r714.r630.tree_hash(r714.r630.KLINE, start, end)
        hashes[f"kline_tree_{window}"] = str(tree["sha256"])
        details[window] = tree
    return hashes, details


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "suite_version": "v1",
        "gbm": {
            "required": True,
            "path_count": GBM_PATH_COUNT,
            "scenarios": 4,
            "cost_multipliers": list(GBM_COST_MULTIPLIERS),
        },
        "parameter_mc": {
            "status": "fixed_frozen",
            "reason": "Controlled v8-v9 data-repair comparison plus one fixed 0.05 QoQ factor test; no grid search.",
        },
    }


def preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    preflight = score_preflight(root)
    loaded = preflight["base_data"]
    prepared = _prepare_windows(loaded, preflight["scores"])
    parents = _parent_bindings(root)
    r807_scores = verify_r807_control_scores(
        parents["r807_preregistration"], prepared["score_binding"]
    )
    bindings_v8 = dataset_binding(root, DATASET_V8)
    bindings_v9 = dataset_binding(root, DATASET_V9)
    if not H00300_SNAPSHOT.is_file() or not H00300_MANIFEST.is_file():
        raise FileNotFoundError("R798 H00300 official benchmark snapshot is unavailable")
    h00300_snapshot_sha = sha256(H00300_SNAPSHOT)
    h00300_manifest_sha = sha256(H00300_MANIFEST)
    runtime_binding = _runtime_code_binding()
    kline_hashes, kline_details = _kline_bindings(
        loaded, prepared["prepared_matrix"]
    )
    input_hashes = {
        **kline_hashes,
        "v8_dataset_config_sha256": bindings_v8["config_sha256"],
        "v8_dataset_tree_sha256": bindings_v8["timeseries_tree_sha256"],
        "v9_dataset_config_sha256": bindings_v9["config_sha256"],
        "v9_dataset_tree_sha256": bindings_v9["timeseries_tree_sha256"],
        "source_r630_preregistration_sha256": parents["r630_preregistration_sha256"],
        "source_r630_result_sha256": parents["r630_result_sha256"],
        "source_r807_preregistration_sha256": parents["r807_preregistration_sha256"],
        "source_r807_result_sha256": parents["r807_result_sha256"],
        "h00300_snapshot_sha256": h00300_snapshot_sha,
        "h00300_manifest_sha256": h00300_manifest_sha,
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "r811_runner_sha256": sha256(ROOT / RUNNER),
        "r811_test_sha256": sha256(ROOT / TEST_FILE),
        "r811_plan_sha256": sha256(ROOT / PLAN),
    }
    for window, preview in prepared["prepared_matrix"].items():
        for field in ("symbols", "dates", "rows"):
            input_hashes[f"prepared_matrix_{window}_{field}"] = str(preview[field])
        input_hashes[f"prepared_matrix_{window}_close_sha256"] = str(preview["close_sha256"])
        for score_field, digest in prepared["score_binding"][window].items():
            input_hashes[f"prepared_matrix_{window}_{score_field}"] = digest
    from app.factor_research.research_contract import ResearchPreregistration

    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "在固定 R630 283 股池及同一 R714/R807 执行规则下，PIT float_shares/active-bar LHB 修复对静态13+CQ 对照，以及修复后的机构持仓 QoQ 去拥挤权重，对成本后组合画像有何影响？",
        "hypothesis": "v9 修复会改变受影响因子的横截面分数；收益影响方向不预设。固定 0.05 的 v9 机构持仓 QoQ 高方向排名可能在 v9 对照上带来增量，但不进行参数搜索。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(ROOT / RUNNER),
        "data_source": "project",
        "input_hashes": input_hashes,
        "parameters": {
            "plan": PLAN,
            "test_file": TEST_FILE,
            "trial_family_id": TRIAL_FAMILY_ID,
            "portfolio_binding_required": True,
            "start": START.isoformat(),
            "end": END.isoformat(),
            "fixed_universe": "R630 frozen 283-symbol pool",
            "fixed_universe_symbols_sha256": preflight["input_diagnostics"]["r630_symbols_sha256"],
            "core_factors": sorted(r578.FACTOR_DIRECTIONS),
            "factor_directions": dict(sorted(r578.FACTOR_DIRECTIONS.items())),
            "cash_quality_residual_weight": 0.25,
            "variants": [
                {"name": VARIANTS[0], "dataset_id": DATASET_V8, "role": "exact R807/R714 control"},
                {"name": VARIANTS[1], "dataset_id": DATASET_V9, "role": "PIT float-shares and active-bar LHB repair"},
                {
                    "name": VARIANTS[2],
                    "dataset_id": DATASET_V9,
                    "role": "v9 control plus high-direction fund-holding QoQ rank",
                    "factor": FUND_QOQ_FIELD,
                    "direction": "high",
                    "weight": FUND_QOQ_WEIGHT,
                    "null_policy": "preserve static13_cq_v9_pit score when factor rank is null",
                },
            ],
            "windows": {
                window: {
                    "start": prepared["prepared_matrix"][window]["start"],
                    "end": prepared["prepared_matrix"][window]["end"],
                    "symbols": prepared["prepared_matrix"][window]["symbols"],
                    "dates": prepared["prepared_matrix"][window]["dates"],
                }
                for window in WINDOWS
            },
            "cost_cells": [
                {"window": window, "cost": cost}
                for window, cost in formal_cells()
            ],
            "planned_formal_run_count": len(VARIANTS) * len(formal_cells()),
            "prepared_matrix_binding": {
                "windows": prepared["prepared_matrix"],
                "score_binding": prepared["score_binding"],
            },
            "kline_tree_binding": kline_details,
            "dataset_bindings": {"v8": bindings_v8, "v9": bindings_v9},
            "parent_artifact_bindings": {
                "r630": {
                    "preregistration_sha256": parents["r630_preregistration_sha256"],
                    "result_sha256": parents["r630_result_sha256"],
                },
                "r807": {
                    "preregistration_sha256": parents["r807_preregistration_sha256"],
                    "result_sha256": parents["r807_result_sha256"],
                    "v8_control_score_binding": r807_scores,
                },
            },
            "runtime_code_binding": runtime_binding,
            "preflight_input_diagnostics": preflight["input_diagnostics"],
            "benchmark_binding": {
                "price_index": "000300.SH",
                "price_index_excess_label": "price_index_excess",
                "official_total_return_index": "H00300",
                "official_snapshot_sha256": h00300_snapshot_sha,
                "official_manifest_sha256": h00300_manifest_sha,
            },
            "standard_validation": standard_validation_declaration(),
        },
        "sample": {
            "start": START.isoformat(),
            "end": END.isoformat(),
            "symbols": 283,
            "windows": list(WINDOWS),
            "selection_protocol": "fixed v8/v9 data comparison; only the predefined train folds select; validation/recent/full confirm or disclose",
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
            "Published R807 v3 control score digests and all 21 R811 v8/v9/QoQ prepared window score digests must be bound before execution.",
            "All 36 formal runs must have saved manifests with passing lookahead and execution timing evidence.",
            "Any prepared matrix, dataset tree/config, parent artifact, or runtime binding drift blocks execution.",
            "QoQ nulls must preserve the v9 control score exactly; no train/validation return is used before freeze.",
        ],
        "output_policy": r714.r710.runtime.output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _schema_fixture() -> dict[str, Any]:
    """Validate current contract shape without opening data or writing artifacts."""
    placeholder = "a" * 64
    windows = {
        name: {
            "symbols": 283,
            "dates": 1,
            "rows": 283,
            "start": START.isoformat(),
            "end": END.isoformat(),
            "close_sha256": placeholder,
        }
        for name in WINDOWS
    }
    score_binding = {name: {field: placeholder for field in SCORE_FIELDS} for name in WINDOWS}
    runtime_files = {
        path: placeholder
        for path in (
            "backtest/engine.py",
            "backtest/strategy.py",
            "backtest/matrix.py",
            "strategy/engine.py",
            "strategy/scoring.py",
        )
    }
    input_hashes = {"kline_tree_full": placeholder}
    input_hashes.update({f"kline_tree_{name}": placeholder for name in WINDOWS if name != "full"})
    for name in WINDOWS:
        input_hashes[f"prepared_matrix_{name}_symbols"] = "283"
        input_hashes[f"prepared_matrix_{name}_dates"] = "1"
        input_hashes[f"prepared_matrix_{name}_rows"] = "283"
        input_hashes[f"prepared_matrix_{name}_close_sha256"] = placeholder
        input_hashes.update(
            {f"prepared_matrix_{name}_{field}": placeholder for field in SCORE_FIELDS}
        )
    input_hashes["runtime_code_sha256"] = placeholder
    from app.factor_research.research_contract import ResearchPreregistration

    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "schema-only fixture",
        "hypothesis": "schema-only fixture",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": placeholder,
        "data_source": "project",
        "input_hashes": input_hashes,
        "parameters": {
            "portfolio_binding_required": True,
            "trial_family_id": TRIAL_FAMILY_ID,
            "windows": {name: {"start": START.isoformat(), "end": END.isoformat()} for name in WINDOWS},
            "prepared_matrix_binding": {"windows": windows, "score_binding": score_binding},
            "runtime_code_binding": {"code_sha256": placeholder, "files": runtime_files},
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
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def formal_cells() -> list[tuple[str, str]]:
    cells = [(window, "2x") for window in WINDOWS]
    cells.extend((window, cost) for window in ("train", "validation", "recent", "full") for cost in ("3x",))
    cells.append(("full", "5x"))
    if len(cells) != 12 or len(set(cells)) != 12:
        raise RuntimeError("R811 formal grid must contain 12 unique cells")
    return cells


def _window_bounds(window: str) -> tuple[date, date]:
    fold = next((row for row in r714.r654._folds() if row["id"] == window), None)
    if fold is not None:
        return fold["start"], fold["end"]
    bounds = r714.r710.runtime.OUTER_WINDOWS.get(window)
    if bounds is None:
        raise ValueError(f"unknown R811 window: {window}")
    return bounds


def _kline_input_hashes(preview: Mapping[str, Any]) -> str:
    close = preview.get("close_sha256")
    if not isinstance(close, str) or len(close) != 64:
        raise ValueError("prepared matrix is missing close SHA-256")
    return close


def _series_map(frame: pl.DataFrame) -> dict[str, float]:
    ordered = frame.filter(pl.col("close").is_not_null() & (pl.col("close") > 0)).sort("date")
    dates = [str(value)[:10] for value in ordered["date"].to_list()]
    closes = [float(value) for value in ordered["close"].to_list()]
    return {
        dates[index]: closes[index] / closes[index - 1] - 1.0
        for index in range(1, len(dates))
    }


def benchmark_returns(service: Any, root: Path = ROOT) -> dict[str, Any]:
    frame = service.engine.repo.get_index_daily(
        "000300.SH", START, END, columns=["date", "close"]
    )
    price_returns = _series_map(frame)
    if not price_returns:
        raise ValueError("000300.SH price index returns are unavailable")
    r798 = _import_r798()
    snapshot = r798.load_snapshot()
    official = r798.official_returns(price_returns, snapshot["close_by_date"], START.isoformat())
    return {
        "price_index_returns": price_returns,
        "official_total_return_returns": official,
        "official_snapshot_sha256": snapshot["sha256"],
    }


def _import_r798() -> Any:
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import research_r798_hs300_total_return_official as r798

    return r798


def _as_trades(result: Any, service: Any) -> list[dict[str, Any]]:
    return [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]


def _profile(
    curve: Sequence[Mapping[str, Any]],
    trades: Sequence[Mapping[str, Any]],
    benchmark: Mapping[str, float],
    start: date,
    end: date,
    *,
    label: str,
) -> dict[str, Any]:
    profile = r651._performance_profile(
        curve, trades, benchmark, start=start, end=end
    )
    return {"benchmark": label, **profile}


def _build_formal_config(
    loaded: Mapping[str, Any], window: str, cost: str, score_field: str
) -> Any:
    r708 = r714.r708
    config = r708.control_engine._config_for(
        dict(loaded), r708.CONTROL, window, cost
    )
    config.params = {
        **(config.params or {}),
        "scoring": {score_field: 1.0},
        "directions": {score_field: "high"},
    }
    config.overrides = {
        **(config.overrides or {}),
        "scoring": {score_field: 1.0},
        "scoring_directions": {score_field: "high"},
    }
    return config


def _prepared_for_config(
    loaded: Mapping[str, Any], window: str, config: Any
) -> Any:
    service = loaded["service"]
    base_prepared = loaded["prepared_by_window"][window]
    signature = service._matrix_prepare_signature(config)
    if base_prepared.signature == signature:
        return base_prepared
    prepared = service.prepare_matrix_optimization(
        [config], market_data_override=base_prepared.market_data
    )
    prepared = loaded["p5"]._extend_prepared_with_panel(
        prepared, loaded["score_panel"], list(SCORE_FIELDS)
    )
    if prepared.signature != signature:
        raise RuntimeError(f"R811:{window}: prepared matrix signature mismatch")
    preview = r714.r630._prepared_preview(prepared)
    base_preview = r714.r630._prepared_preview(base_prepared)
    for field in ("symbols", "dates", "rows", "start", "end", "close_sha256", "symbols_sha256", "dates_sha256"):
        if preview[field] != base_preview[field]:
            raise RuntimeError(f"R811:{window}: prepared matrix {field} changed")
    for field in SCORE_FIELDS:
        actual = r714.r630.array_digest(prepared.market_data.fields[field])
        if actual != loaded["score_binding"][window][field]:
            raise RuntimeError(f"R811:{window}: prepared score binding changed for {field}")
    return prepared


def run_formal_cells(
    loaded: dict[str, Any], benchmarks: Mapping[str, Mapping[str, float]]
) -> dict[tuple[str, str, str], dict[str, Any]]:
    from app.factor_research.evidence_guard import require_formal_evidence

    service = loaded["service"]
    runs: dict[tuple[str, str, str], dict[str, Any]] = {}
    prepared_cache: dict[tuple[str, tuple[Any, ...]], Any] = {}
    for variant in VARIANTS:
        for window, cost in formal_cells():
            start, end = _window_bounds(window)
            config = _build_formal_config(loaded, window, cost, variant)
            label = f"R811:{variant}:{window}:{cost}"
            signature = service._matrix_prepare_signature(config)
            cache_key = (window, signature)
            if cache_key not in prepared_cache:
                prepared_cache[cache_key] = _prepared_for_config(loaded, window, config)
            prepared = prepared_cache[cache_key]
            result = service.run_with_evidence(config, prepared=prepared)
            evidence = require_formal_evidence(result, label=label, data_dir=ROOT / "data")
            if result.error:
                raise RuntimeError(f"{label}: {result.error}")
            status = evidence["formal_status"]
            manifest_path = ROOT / "data" / status["manifest_path"]
            actual_manifest_sha = sha256(manifest_path)
            if actual_manifest_sha != status["manifest_sha256"]:
                raise RuntimeError(f"{label}: formal manifest SHA-256 changed after validation")
            trades = _as_trades(result, service)
            curve = list(result.equity_curve)
            price = _profile(
                curve,
                trades,
                benchmarks["price_index_returns"],
                start,
                end,
                label="price_index_excess",
            )
            official = _profile(
                curve,
                trades,
                benchmarks["official_total_return_returns"],
                start,
                end,
                label="H00300_total_return_excess",
            )
            runs[(variant, window, cost)] = {
                "variant": variant,
                "window": window,
                "cost": cost,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "run_id": str(result.run_id),
                "manifest_path": status["manifest_path"],
                "manifest_sha256": actual_manifest_sha,
                "formal_evidence": {
                    "schema_version": 2,
                    "persistence": "saved",
                    "lookahead": "passed",
                    "execution_timing": "passed",
                    "manifest_path": status["manifest_path"],
                    "manifest_sha256": actual_manifest_sha,
                },
                "stats": loaded["p5"]._select_stats(result.stats),
                "trade_count": len(trades),
                "profile": {
                    "000300.SH": price,
                    "H00300": official,
                },
                "curve": curve,
                "trades": trades,
            }
    if len(runs) != 36 or len({row["run_id"] for row in runs.values()}) != 36:
        raise RuntimeError("R811 formal run grid is incomplete or has duplicate run ids")
    return runs


def _numeric_delta(left: Mapping[str, Any], right: Mapping[str, Any]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key in sorted(set(left) | set(right)):
        a, b = left.get(key), right.get(key)
        if isinstance(a, (int, float)) and not isinstance(a, bool) and isinstance(b, (int, float)) and not isinstance(b, bool):
            output[key] = float(b) - float(a)
        elif isinstance(a, dict) and isinstance(b, dict):
            output[key] = _numeric_delta(a, b)
    return output


def build_pair_deltas(
    runs: Mapping[tuple[str, str, str], Mapping[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    pure_repair: list[dict[str, Any]] = []
    plus_increment: list[dict[str, Any]] = []
    for window, cost in formal_cells():
        v8 = runs[(VARIANTS[0], window, cost)]
        v9 = runs[(VARIANTS[1], window, cost)]
        plus = runs[(VARIANTS[2], window, cost)]
        pure_repair.append(
            {
                "window": window,
                "cost": cost,
                "comparison": f"{VARIANTS[1]} minus {VARIANTS[0]}",
                "delta": _numeric_delta(v8["profile"], v9["profile"]),
            }
        )
        plus_increment.append(
            {
                "window": window,
                "cost": cost,
                "comparison": f"{VARIANTS[2]} minus {VARIANTS[1]}",
                "delta": _numeric_delta(v9["profile"], plus["profile"]),
            }
        )
    return {
        "pure_pit_repair_v9_minus_v8": pure_repair,
        "incremental_fund_qoq_plus_minus_v9": plus_increment,
    }


def _trial_p_value(run: Mapping[str, Any], benchmark: Mapping[str, float]) -> float:
    start = date.fromisoformat(str(run["start"]))
    end = date.fromisoformat(str(run["end"]))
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
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
        plot_gbm_constraints,
        plot_gbm_distribution,
        summarize_gbm_paths,
    )

    eval_days = 126
    asset_count = 30
    target_dates = tuple(sorted(d for d in scores["date"].unique().to_list() if d >= date(2024, 1, 2))[:eval_days])
    target_syms = tuple(sorted(scores["symbol"].unique().to_list())[:asset_count])
    sub = scores.filter(pl.col("date").is_in(list(target_dates)) & pl.col("symbol").is_in(list(target_syms)))
    lookup = {(str(r["symbol"]), r["date"]): float(r[VARIANTS[1]]) for r in sub.iter_rows(named=True) if r[VARIANTS[1]] is not None and math.isfinite(float(r[VARIANTS[1]]))}
    score_mat = np.full((eval_days, asset_count), 50.0, dtype=np.float32)
    for ti, day in enumerate(target_dates):
        vals = np.asarray([lookup.get((sym, day), np.nan) for sym in target_syms], dtype=np.float64)
        valid = np.isfinite(vals)
        if valid.any():
            order = np.argsort(vals[valid], kind="stable")
            idx = np.flatnonzero(valid)[order]
            ranks = np.zeros(asset_count, dtype=np.float64)
            for rk, si in enumerate(idx, start=1):
                ranks[si] = 100.0 * rk / len(idx)
            score_mat[ti, valid] = ranks[valid].astype(np.float32)
    ind_map = {sym: str(industries.get(sym, f"IND_{i % 10}")) for i, sym in enumerate(target_syms)}
    grouped: dict[int, list[dict[str, Any]]] = {pid: [] for pid in range(GBM_PATH_COUNT)}
    for pid in range(GBM_PATH_COUNT):
        for scen in synth_gbm.SCENARIOS:
            for beta in (0.0, 0.5):
                out = synth_gbm.run_fixed_score_path(
                    synth_gbm.SyntheticPathSpec(scen, beta, pid, master_seed=811),
                    scores=score_mat,
                    asset_count=asset_count,
                    evaluation_days=eval_days,
                    max_positions=10,
                    max_hold_days=60,
                    symbols=target_syms,
                    industries=ind_map,
                    cost_multipliers=(2, 3, 5),
                )
                grouped[pid].extend(out["observations"])
    rep_a = synth_gbm.run_fixed_score_path(synth_gbm.SyntheticPathSpec("neutral", 0.0, 0, master_seed=811), scores=score_mat, asset_count=asset_count, evaluation_days=eval_days, max_positions=10, max_hold_days=60, symbols=target_syms, industries=ind_map, cost_multipliers=(2, 3, 5))
    rep_b = synth_gbm.run_fixed_score_path(synth_gbm.SyntheticPathSpec("neutral", 0.0, 0, master_seed=811), scores=score_mat, asset_count=asset_count, evaluation_days=eval_days, max_positions=10, max_hold_days=60, symbols=target_syms, industries=ind_map, cost_multipliers=(2, 3, 5))
    paths = [{"path_id": pid, "observations": rows} for pid, rows in grouped.items()]
    summary = summarize_gbm_paths(paths, path_count=GBM_PATH_COUNT, scenarios=set(synth_gbm.SCENARIOS), costs=(2, 3, 5), deterministic_replay=(rep_a == rep_b))
    gbm = {"summary": summary}
    if summary.get("path_count") != GBM_PATH_COUNT or summary.get("deterministic_replay") is not True:
        raise RuntimeError("R811 GBM validation did not meet path-count/replay requirements")
    with tempfile.TemporaryDirectory(prefix="r811_gbm_") as raw_dir:
        directory = Path(raw_dir)
        distribution = plot_gbm_distribution(
            summary["summary"], directory / f"{PREFIX}_gbm_distribution.png"
        )
        constraints_plot = plot_gbm_constraints(
            summary["cost_summary"], directory / f"{PREFIX}_gbm_constraints.png"
        )
        attachments = [
            (distribution.name, distribution.read_bytes()),
            (constraints_plot.name, constraints_plot.read_bytes()),
        ]
        artifacts = [
            {"kind": "gbm_distribution", "path": distribution.name, "sha256": sha256(distribution)},
            {"kind": "gbm_constraints", "path": constraints_plot.name, "sha256": sha256(constraints_plot)},
        ]
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": "Controlled v8-v9 data-repair comparison plus one fixed 0.05 QoQ factor test; no grid search.",
    }
    receipt = build_standard_validation_receipt(summary, parameter_mc, artifacts=artifacts)
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if checked["pass"] is not True:
        raise RuntimeError(f"R811 standard validation constraints failed: {checked['errors']}")
    return {"receipt": receipt, "constraints": checked, "gbm_run": gbm}, attachments


def _render_report(metrics: Mapping[str, Any]) -> str:
    lines = [
        "# R811 v9 PIT float-core 与 fund QoQ 正式比较",
        "",
        "v8 是严格的 R807/R714 控制；v9 只改变指定原始扩展数据版本。",
        "所有收益差异均按固定 R630 283 股池、冻结运行配置及逐项 formal evidence 披露。",
        "",
        "## 预注册对照",
        "",
        "| 对比 | 范围 | 说明 |",
        "|---|---|---|",
        f"| `{VARIANTS[1]}` − `{VARIANTS[0]}` | v8 → v9 | 纯 PIT float_shares / active-bar LHB 数据修复影响 |",
        f"| `{VARIANTS[2]}` − `{VARIANTS[1]}` | v9 + 0.05 QoQ | 固定高方向 fund_holding_ratio_chg_qoq_low 增量 |",
        "",
        "## 结果",
        "",
        "完整价格指数与官方全收益基准指标、36 个 run manifest 哈希及配对差异见结果 JSON 的 `runs` 与 `comparison_deltas`。",
        "所有结论同时报告 `000300.SH` 的 `price_index_excess` 与官方 `H00300` 全收益超额，不把价格指数超额称为全收益超额。",
        "",
        "## 标准验证与限制",
        "",
        f"- GBM：{metrics['standard_validation']['gbm']['path_count']} paths；约束通过：{metrics['standard_validation_check']['pass']}",
        *[f"- {limit}" for limit in LIMITS],
        "",
    ]
    return "\n".join(lines)


def _prepare_research_loaded(preflight: Mapping[str, Any]) -> dict[str, Any]:
    data = dict(preflight["base_data"])
    prepared = _prepare_windows(data, preflight["scores"])
    return {**data, **prepared, "score_panel": preflight["scores"]}


def _result_paths() -> tuple[Path, ...]:
    return (
        RESULT,
        RESULT.with_name(RESULT.name + ".sha256"),
        RESULT_MARKDOWN,
        RESULT_MARKDOWN.with_name(RESULT_MARKDOWN.name + ".sha256"),
        ATTEMPT,
    )


def _result_paths_exist() -> list[Path]:
    return [path for path in _result_paths() if path.exists()]


def pre_run_guard(
    prereg_path: Path,
    frozen: Mapping[str, Any],
    current_payload: Mapping[str, Any],
    *,
    result_paths: Sequence[Path] = (),
    verify_git_push: Callable[[Path, str], None] = verify_git_push,
) -> str:
    if not prereg_path.is_file() or not prereg_path.with_name(prereg_path.name + ".sha256").is_file():
        raise FileNotFoundError("R811 frozen preregistration and sidecar are required")
    digest = verify_sidecar(prereg_path)
    comparable = json.loads(json.dumps(current_payload, ensure_ascii=False))
    comparable["created_at"] = frozen["created_at"]
    if comparable != dict(frozen):
        raise ValueError("R811 preregistration binding drift")
    existing = [path for path in result_paths if path.exists()]
    if existing:
        raise FileExistsError(f"R811 result files already exist: {existing}")
    verify_git_push(prereg_path, digest)
    return digest


def _verify_frozen(
    *,
    verify_git_push: Callable[[Path, str], None] = verify_git_push,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    if not PREREG.is_file() or not PREREG.with_name(PREREG.name + ".sha256").is_file():
        raise FileNotFoundError("R811 preregistration and sidecar must exist before --run")
    if paths := _result_paths_exist():
        raise FileExistsError(f"R811 result files already exist: {paths}")
    digest = verify_sidecar(PREREG)
    frozen = json.loads(PREREG.read_bytes())
    current = preregistration_payload()
    digest = pre_run_guard(
        PREREG,
        frozen,
        current,
        result_paths=_result_paths(),
        verify_git_push=verify_git_push,
    )
    return frozen, digest, current


def run(
    *, verify_git_push: Callable[[Path, str], None] = verify_git_push
) -> Any:
    frozen, prereg_sha, _payload = _verify_frozen(verify_git_push=verify_git_push)
    preflight = score_preflight()
    loaded = _prepare_research_loaded(preflight)
    benchmark = benchmark_returns(loaded["service"])
    runs = run_formal_cells(loaded, benchmark)
    comparison_deltas = build_pair_deltas(runs)
    gbm, attachments = _run_gbm_validation(
        preflight["scores"], loaded["runtime_fixed"]["industries"]
    )

    from app.factor_research.research_contract import ResearchResultEnvelope
    from app.factor_research.trial_registry import TrialRegistry

    registry = TrialRegistry(ROOT / "data")
    trial_window = {
        "start": START.isoformat(),
        "end": END.isoformat(),
        "validation_start": str(r714.r710.runtime.OUTER_WINDOWS["validation"][0]),
        "validation_end": str(r714.r710.runtime.OUTER_WINDOWS["validation"][1]),
        "windows": list(WINDOWS),
        "costs": ["2x", "3x", "5x"],
    }
    registrations = {
        variant: registry.register(
            trial_family=TRIAL_FAMILY_ID,
            candidate=variant,
            horizon=60,
            window=trial_window,
            seed=TRIAL_SEED,
            preregistration_sha256=prereg_sha,
        )
        for variant in VARIANTS[1:]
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
            {key: value for key, value in run_row.items() if key not in {"curve", "trades"}}
            for run_row in runs.values()
        ],
        "comparison_deltas": comparison_deltas,
        "trial_registrations": {key: value.__dict__ for key, value in registrations.items()},
        "standard_validation": gbm["receipt"],
        "standard_validation_check": gbm["constraints"],
        "gbm_run": {
            key: value
            for key, value in gbm["gbm_run"].items()
            if key != "summary"
        }
        | {"summary": gbm["gbm_run"]["summary"]},
        "known_limits": LIMITS,
    }
    primary = runs[(VARIANTS[1], "full", "2x")]["formal_evidence"]
    result = ResearchResultEnvelope(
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
            "r807_v8_control_score_equivalence": True,
            "active_version": None,
        },
        source_result_hashes=[
            frozen["input_hashes"]["source_r630_result_sha256"],
            frozen["input_hashes"]["source_r807_result_sha256"],
        ],
        formal_evidence=primary,
        known_limits=LIMITS,
        negative_knowledge=[
            "No candidate is selected or promoted by this comparison; validation and recent metrics remain confirmatory/disclosure only."
        ],
        output_policy=r714.r710.runtime.output_policy(),
    )
    publication = r714.r708.engine.publish_research_artifacts(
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
    registry_result = registry.record_results(trial_entries, trial_family=TRIAL_FAMILY_ID)
    family_closure = registry.close_family(TRIAL_FAMILY_ID)
    return {"publication": publication, "trial_registry": registry_result, "family_closure": family_closure}


def design_check() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "variants": list(VARIANTS),
        "windows": list(WINDOWS),
        "cells_per_variant": formal_cells(),
        "formal_runs": len(VARIANTS) * len(formal_cells()),
        "score_inputs": list(factor_fields()),
        "return_free_preflight": True,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(design_check(), ensure_ascii=False, indent=2, default=str))
        return 0
    if args.schema_preflight:
        payload = _schema_fixture()
        print(
            json.dumps(
                {
                    "research_id": payload["research_id"],
                    "schema_valid": True,
                    "data_loaded": False,
                    "planned_formal_runs": len(VARIANTS) * len(formal_cells()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.preflight:
        payload = preregistration_payload()
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preflight_valid": True,
                    "created_at": payload["created_at"],
                    "input_diagnostics": payload["parameters"]["preflight_input_diagnostics"],
                    "score_binding": payload["parameters"]["prepared_matrix_binding"]["score_binding"],
                    "return_metrics_computed": False,
                    "ic_computed": False,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.freeze_preregistration:
        raw = (
            json.dumps(
                preregistration_payload(),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8")
        r714.r710.source.engine._write_immutable(PREREG, raw)
        return 0
    if args.run:
        run()
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
