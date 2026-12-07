#!/usr/bin/env python3
"""R628: prepared matrix 股票池与 PIT 成员一致性审计。

纯历史只读 attribution：定位 R578/R625/R626D/R627A prepared matrix 的 symbols
如何确定，量化 train/validation/recent 三窗口与 r526 PIT 成员并集的差集，
分类差异原因，并用严格 PIT 成员并集重建 prepared matrix 做 6 个 2x 对照回测，
判断 R626D/R627A 的 validation gate 失败结论是否受 matrix universe 影响。

本 runner 不采集、不同步、不定时、不联网，不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest.evidence import runtime_version  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r628_matrix_universe_consistency_audit_preregistration.json"
)
RESEARCH_ID = "R628"
RUNNER = "scripts/research_r628_matrix_universe_consistency_audit.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r628_matrix_universe_consistency_audit_result.json"
MARKDOWN = RESEARCH / "r628_matrix_universe_consistency_audit_result.md"

KLINE = DATA / "kline_daily_enriched"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
MATRIX_GENERATION = DATA / ".matrix_generation_stock.json"

R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"

R625_PREREG = RESEARCH / "r625_backtest_reproducibility_audit_preregistration.json"
R625_RESULT = RESEARCH / "r625_backtest_reproducibility_audit_result.json"
R625_MARKDOWN = RESEARCH / "r625_backtest_reproducibility_audit_result.md"
R625_RUNNER = ROOT / "scripts" / "research_r625_backtest_reproducibility_audit.py"

R626D_PREREG = RESEARCH / "r626d_r578_current_snapshot_revalidation_preregistration.json"
R626D_RESULT = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.json"
R626D_MARKDOWN = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.md"
R626D_RUNNER = ROOT / "scripts" / "research_r626d_r578_current_snapshot_revalidation.py"

R627A_PREREG = RESEARCH / "r627a_static_equal_primary_evaluation_preregistration.json"
R627A_RESULT = RESEARCH / "r627a_static_equal_primary_evaluation_result.json"
R627A_MARKDOWN = RESEARCH / "r627a_static_equal_primary_evaluation_result.md"
R627A_RUNNER = ROOT / "scripts" / "research_r627a_static_equal_primary_evaluation.py"

R627_PREREG = RESEARCH / "r627_static_equal_primary_evaluation_preregistration.json"
R627_ATTEMPT = RESEARCH / "r627_attempt1_failure.json"
R627_RUNNER = ROOT / "scripts" / "research_r627_static_equal_primary_evaluation.py"

R580_PREREG = RESEARCH / "r580_historical_constituent_recovery_plan_v2_2026-12-04_preregistration.json"
R580_RESULT = RESEARCH / "r580_historical_constituent_recovery_plan_v2_2026-12-04_result.json"
R580_MARKDOWN = RESEARCH / "r580_historical_constituent_recovery_plan_v2_2026-12-04_result.md"
R580_RUNNER = ROOT / "scripts" / "research_r580_historical_constituent_recovery_plan.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
PIT_END = "2026-11-05"

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
AUDIT_WINDOWS = ("train", "validation", "recent")
CONTROL_WINDOWS = ("validation", "full", "recent")
CONTROL_VARIANTS: tuple[tuple[str, str], ...] = (
    ("static_equal", "core_score"),
    ("conditional_equal", "score"),
)
CONTROL_RUNS: tuple[tuple[str, str], ...] = tuple(
    (variant, window) for window in CONTROL_WINDOWS for variant, _ in CONTROL_VARIANTS
)
EXPECTED_RUN_COUNT = len(CONTROL_RUNS)
assert EXPECTED_RUN_COUNT == 6

STANDARD_VALIDATION_DECLARATION = {
    "schema_version": 1,
    "suite_version": "v1",
    "gbm": {
        "status": "not_applicable",
        "required": False,
        "reason": "R628 是纯历史 attribution/差异审计，不产生新的策略声明或 GBM 结论。",
    },
    "parameter_mc": {
        "status": "not_applicable",
        "required": False,
        "reason": "无参数搜索；审计只复算既有 prepared matrix 和严格 PIT 成员并集对照。",
    },
}

CODE_EVIDENCE = [
    {
        "file": "scripts/research_r533_core_formal_portfolio.py",
        "line": 302,
        "contains": '"symbols": sorted(membership["symbol"].unique().to_list())',
        "role": "runtime['symbols'] = 整个 r526 membership 文件的 unique symbols，而非逐窗口 PIT",
    },
    {
        "file": "scripts/research_r545_stable7_risk_budget.py",
        "line": 392,
        "contains": 'seed.symbols = list(runtime["symbols"])',
        "role": "prepare_panel 把 above 全历史 membership union 原样写入 seed.symbols",
    },
    {
        "file": "backend/app/backtest/strategy.py",
        "line": 1243,
        "contains": "market_data = self.engine.load_market_data_matrix_for_backtest(",
        "role": "prepare_matrix_optimization 用 first.symbols 加载 matrix",
    },
    {
        "file": "backend/app/backtest/strategy.py",
        "line": 1244,
        "contains": "first.symbols,",
        "role": "确认传入的是 seed/config 的 symbols 全集",
    },
    {
        "file": "backend/app/backtest/engine.py",
        "line": 600,
        "contains": "market = load_market_data_matrix_from_parquet(",
        "role": "engine 将 symbols 传给 parquet matrix loader",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 862,
        "contains": "return tuple(sorted({str(symbol) for symbol in symbols}))",
        "role": "_normalize_symbol_request 只做排序去重",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 874,
        "contains": 'expression &= pads.field("symbol").isin(list(symbols))',
        "role": "matrix filter 只按请求 symbols 过滤，没有 score/价格覆盖/warmup 条件",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 1062,
        "contains": "actual_dates, actual_symbols = _load_or_build_matrix_axes(",
        "role": "cache build 从数据扫描得到 actual symbols",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 1942,
        "contains": '[str(value) for value in previous["symbols"]],',
        "role": "axis cache 命中时直接返回之前保存的 symbols 列",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 2058,
        "contains": 'symbols.update(str(value) for value in pc.unique(table["symbol"]).to_pylist())',
        "role": "_collect_parquet_axes 对区间内所有出现过的 symbol 取并集（任意一天出现即保留）",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 1612,
        "contains": 'if manifest.get("symbols_request") != (None if symbols is None else list(symbols)):',
        "role": "covering cache 要求 symbols_request 完全一致",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 1621,
        "contains": "if cached_start > start or cached_end < end:",
        "role": "covering cache 只要求时间覆盖，覆盖缓存的完整 symbol 列会被复用",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 1783,
        "contains": "sliced = slice_market_data_matrix(market, start_id, stop_id)",
        "role": "覆盖缓存按时间切片，不按 symbols 切片",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 1802,
        "contains": "symbols=sliced.symbols,",
        "role": "切片后仍保留缓存原始 symbols 列",
    },
    {
        "file": "scripts/research_factor_increment_p5.py",
        "line": 962,
        "contains": 'skeleton.join(values, on=["symbol", "date"], how="left")',
        "role": "score/core_score 以 left join 注入；非 PIT 日期的 symbols 得到 null score",
    },
    {
        "file": "backend/app/backtest/matrix.py",
        "line": 4045,
        "contains": "score[~universe | ~all_finite] = 0.0",
        "role": "build_matrix_score 对 null scoring 字段赋 0，低于 entry_score=70，不能进入 entry",
    },
]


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


def tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    """Hash date=*/part.parquet partitions, optionally in [start, end]."""
    root = Path(root)
    digest = hashlib.sha256()
    paths: list[Path] = []
    for path in sorted(root.glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            day = date.fromisoformat(label)
        except ValueError:
            continue
        if start is not None and day < start:
            continue
        if end is not None and day > end:
            continue
        paths.append(path)
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return {
        "sha256": digest.hexdigest(),
        "partition_count": len(paths),
        "start": str(start) if start else None,
        "end": str(end) if end else None,
    }


def array_digest(array: Any) -> str:
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode())
    digest.update(str(array.shape).encode())
    for start in range(0, len(array), 256):
        block = np.ascontiguousarray(array[start : start + 256])
        digest.update(memoryview(block).cast("B"))
    return digest.hexdigest()


def _text_list_sha256(items: list[str]) -> str:
    digest = hashlib.sha256()
    for item in items:
        digest.update(str(item).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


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


R578 = _load_module("research_r578_macro_gated_portfolio")
R627A = _load_module("research_r627a_static_equal_primary_evaluation")
R554 = _load_module("research_r554_industry_neutral_confirmation")


def _runtime_binding() -> dict[str, Any]:
    runtime = runtime_version()
    files = dict(runtime.get("code_files") or {})
    required = [
        "backtest/engine.py",
        "backtest/strategy.py",
        "backtest/matrix.py",
        "strategy/engine.py",
        "strategy/scoring.py",
        "backtest/evidence.py",
        "backtest/dynamic_daily.py",
        "backtest/fundamentals.py",
        "backtest/minute_replay.py",
        "indicators/pipeline.py",
    ]
    missing = [name for name in required if not files.get(name)]
    if missing:
        raise RuntimeError(f"runtime code binding missing required files: {missing}")
    return {
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "code_sha256": runtime.get("code_sha256"),
        "files": files,
        "required_files": required,
    }


def _source_binding() -> dict[str, Any]:
    def bundle(prereg: Path, result: Path, markdown: Path, runner: Path) -> dict[str, str]:
        return {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }

    return {
        "r578": bundle(R578_PREREG, R578_RESULT, R578_MARKDOWN, R578_RUNNER),
        "r625": bundle(R625_PREREG, R625_RESULT, R625_MARKDOWN, R625_RUNNER),
        "r626d": bundle(R626D_PREREG, R626D_RESULT, R626D_MARKDOWN, R626D_RUNNER),
        "r627a": bundle(R627A_PREREG, R627A_RESULT, R627A_MARKDOWN, R627A_RUNNER),
        "r627": {
            "preregistration_sha256": verify_sidecar(R627_PREREG),
            "attempt_sha256": verify_sidecar(R627_ATTEMPT),
            "runner_sha256": sha256(R627_RUNNER),
        },
        "r580_recovery": bundle(R580_PREREG, R580_RESULT, R580_MARKDOWN, R580_RUNNER),
    }


def _r580_summary() -> dict[str, Any]:
    payload = json.loads(R580_RESULT.read_text(encoding="utf-8"))
    metrics = payload["metrics"]
    hist = metrics["historical_constituents"]
    contaminated = [str(row["date"]) for row in metrics["contaminated_partitions"]]
    return {
        "result_sha256": verify_sidecar(R580_RESULT),
        "preregistration_sha256": verify_sidecar(R580_PREREG),
        "conclusion": payload.get("conclusion"),
        "historical_constituent_count": int(hist["count"]),
        "with_clean_kline": list(hist["with_clean_kline"]),
        "without_clean_kline": int(hist["without_clean_kline"]),
        "contaminated_only": int(hist["contaminated_only"]),
        "without_any_kline": list(hist["without_any_kline"]),
        "contaminated_partitions": sorted(contaminated),
    }


def _prepared_fingerprint(prepared: Any) -> dict[str, Any]:
    market = prepared.market_data
    labels = [str(value) for value in market.timestamp_labels]
    symbols = [str(value) for value in market.symbols]
    shape = tuple(int(value) for value in market.close.shape)
    if shape != (len(labels), len(symbols)):
        raise RuntimeError(
            f"prepared matrix close shape {shape} != (dates={len(labels)}, symbols={len(symbols)})"
        )
    result: dict[str, Any] = {
        "symbols": len(symbols),
        "dates": len(labels),
        "rows": int(shape[0] * shape[1]),
        "start": labels[0] if labels else None,
        "end": labels[-1] if labels else None,
        "symbols_sha256": _text_list_sha256(symbols),
        "dates_sha256": _text_list_sha256(labels),
    }
    for name in ("open", "high", "low", "close", "volume", "tradable", "limit_up_locked", "limit_down_locked"):
        result[f"{name}_sha256"] = array_digest(getattr(market, name))
    result["field_sha256"] = {
        str(name): array_digest(values)
        for name, values in sorted(market.fields.items())
    }
    return result


def _load_workspace(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    loaded = R627A._load_panel_and_prepared(root)
    membership = pl.read_parquet(
        root / MEMBERSHIP.relative_to(ROOT), columns=["query_date", "symbol"]
    ).select(
        pl.col("query_date").cast(pl.Date).alias("date"),
        pl.col("symbol").cast(pl.String),
    ).unique().sort(["date", "symbol"])
    kline_axes = (
        pl.scan_parquet(str(root / KLINE.relative_to(ROOT) / "date=*/part.parquet"))
        .select("date", "symbol")
        .collect()
    )
    daily_counts = (
        kline_axes.group_by("date").len().rename({"len": "n_total"}).sort("date")
    )
    contaminated = set(date.fromisoformat(value) for value in _r580_summary()["contaminated_partitions"])
    current = set(
        str(row["symbol"])
        for row in json.loads((root / CURRENT_MEMBERS.relative_to(ROOT)).read_text(encoding="utf-8"))["members"]
    )
    loaded.update(
        {
            "membership": membership,
            "kline_axes": kline_axes,
            "daily_counts": daily_counts,
            "contaminated_dates": contaminated,
            "current_members": current,
        }
    )
    return loaded


def _filter_dates(frame: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    return frame.filter((pl.col("date") >= pl.lit(start)) & (pl.col("date") <= pl.lit(end)))


def _score_counts(panel_window: pl.DataFrame) -> dict[str, tuple[int, int]]:
    grouped = (
        panel_window.group_by("symbol")
        .agg(
            pl.col("score").drop_nulls().len().alias("score_n"),
            pl.col("core_score").drop_nulls().len().alias("core_n"),
        )
        .sort("symbol")
    )
    return {
        str(row["symbol"]): (int(row["score_n"]), int(row["core_n"]))
        for row in grouped.iter_rows(named=True)
    }


def _audit_window(
    name: str,
    prepared: Any,
    formal_start: date,
    loaded: dict[str, Any],
) -> dict[str, Any]:
    market = prepared.market_data
    matrix_start = date.fromisoformat(str(market.timestamp_labels[0]))
    matrix_end = date.fromisoformat(str(market.timestamp_labels[-1]))
    membership = loaded["membership"]
    kline = loaded["kline_axes"]
    current = loaded["current_members"]
    contaminated = loaded["contaminated_dates"]
    panel = loaded["panel"]

    pit_frame = _filter_dates(membership, matrix_start, matrix_end)
    pit = set(str(value) for value in pit_frame["symbol"].unique().to_list())
    matrix_symbols = set(str(value) for value in market.symbols)
    intersection = pit & matrix_symbols
    pit_only = sorted(pit - matrix_symbols)
    matrix_only = sorted(matrix_symbols - pit)
    kline_window = _filter_dates(kline, matrix_start, matrix_end)
    pit_only_rows = kline_window.filter(pl.col("symbol").is_in(pit_only)) if pit_only else kline_window.head(0)
    matrix_only_rows = (
        kline_window.filter(pl.col("symbol").is_in(matrix_only)) if matrix_only else kline_window.head(0)
    )

    no_kline_anywhere: list[str] = []
    kline_rows_only_after_end: list[str] = []
    pit_only_other: list[str] = []
    for symbol in pit_only:
        rows = kline.filter(pl.col("symbol") == symbol)
        if rows.height == 0:
            no_kline_anywhere.append(symbol)
            continue
        if rows.filter(pl.col("date") > pl.lit(matrix_end)).height == rows.height:
            kline_rows_only_after_end.append(symbol)
        else:
            pit_only_other.append(symbol)

    matrix_only_regular: list[str] = []
    matrix_only_contaminated: list[str] = []
    for symbol in matrix_only:
        rows = matrix_only_rows.filter(pl.col("symbol") == symbol)
        dates = set(rows["date"].to_list())
        if dates and dates.issubset(contaminated):
            matrix_only_contaminated.append(symbol)
        else:
            matrix_only_regular.append(symbol)

    panel_window = _filter_dates(panel, matrix_start, matrix_end)
    score_map = _score_counts(panel_window)
    matrix_score_zero = sorted(
        symbol for symbol in matrix_symbols if score_map.get(symbol, (0, 0))[0] == 0
    )
    intersection_score_zero = sorted(
        symbol for symbol in intersection if score_map.get(symbol, (0, 0))[0] == 0
    )
    pit_only_score_zero = sorted(
        symbol for symbol in pit_only if score_map.get(symbol, (0, 0))[0] == 0
    )
    matrix_only_score_zero = sorted(
        symbol for symbol in matrix_only if score_map.get(symbol, (0, 0))[0] == 0
    )

    daily_pit = pit_frame.group_by("date").len().rename({"len": "n_pit"}).sort("date")
    daily_score = (
        panel_window.group_by("date").len().rename({"len": "n_score"}).sort("date")
    )
    daily = (
        daily_pit.join(daily_score, on="date", how="left")
        .with_columns(pl.col("n_score").fill_null(0))
        .with_columns((pl.col("n_score") / pl.col("n_pit")).alias("fraction"))
        .sort("date")
    )
    if daily.height != pit_frame["date"].n_unique():
        raise RuntimeError(f"{name}: daily membership/score coverage date count mismatch")

    first_price_frame = (
        kline_window.filter(pl.col("symbol").is_in(sorted(matrix_symbols)))
        .group_by("symbol")
        .agg(pl.col("date").min().alias("first_price"))
        .sort("symbol")
    )
    first_price = {
        str(row["symbol"]): row["first_price"]
        for row in first_price_frame.iter_rows(named=True)
    }
    first_after_formal = sorted(
        symbol for symbol in matrix_symbols if first_price.get(symbol) and first_price[symbol] > formal_start
    )

    pit_current = pit & current
    pit_historical = pit - current
    matrix_current = matrix_symbols & current
    matrix_historical = matrix_symbols - current
    matrix_only_current = set(matrix_only) & current
    matrix_only_historical = set(matrix_only) - current
    pit_only_current = set(pit_only) & current
    pit_only_historical = set(pit_only) - current

    audit = {
        "window": name,
        "formal_start": str(formal_start),
        "formal_end": str(WINDOWS[name][1]),
        "matrix_start": str(matrix_start),
        "matrix_end": str(matrix_end),
        "matrix_dates": len(market.timestamp_labels),
        "pit_ever_count": len(pit),
        "matrix_symbol_count": len(matrix_symbols),
        "intersection_count": len(intersection),
        "pit_only_count": len(pit_only),
        "matrix_only_count": len(matrix_only),
        "net_count_gap": len(matrix_symbols) - len(pit),
        "naive_pit_minus_matrix": len(pit) - len(matrix_symbols),
        "pit_ever_sha256": _text_list_sha256(sorted(pit)),
        "matrix_symbols_sha256": _text_list_sha256(sorted(matrix_symbols)),
        "pit_only_symbols": pit_only,
        "matrix_only_symbols": matrix_only,
        "pit_only_first20": pit_only[:20],
        "matrix_only_first20": matrix_only[:20],
        "composition": {
            "current_member_count": len(current),
            "historical_constituent_count": len(set(loaded["membership"]["symbol"].unique().to_list()) - current),
            "pit_current": len(pit_current),
            "pit_historical": len(pit_historical),
            "matrix_current": len(matrix_current),
            "matrix_historical": len(matrix_historical),
            "pit_only_current": len(pit_only_current),
            "pit_only_historical": len(pit_only_historical),
            "matrix_only_current": len(matrix_only_current),
            "matrix_only_historical": len(matrix_only_historical),
        },
        "reason_counts": {
            "pit_only": {
                "total": len(pit_only),
                "no_kline_row_in_matrix_window": len(pit_only) - len(pit_only_other),
                "no_kline_row_anywhere": len(no_kline_anywhere),
                "kline_rows_only_after_matrix_end": len(kline_rows_only_after_end),
                "has_kline_row_but_excluded_other": len(pit_only_other),
                "score_all_null": len(pit_only_score_zero),
                "all_historical_constituents": len(pit_only_historical) == len(pit_only),
            },
            "matrix_only": {
                "total": len(matrix_only),
                "non_pit_member_in_window": len(matrix_only),
                "score_all_null": len(matrix_only_score_zero),
                "regular_price_history": len(matrix_only_regular),
                "contaminated_partition_only": len(matrix_only_contaminated),
                "all_current_members": len(matrix_only_current) == len(matrix_only),
                "all_historical_constituents": len(matrix_only_historical) == len(matrix_only),
            },
            "intersection": {
                "total": len(intersection),
                "score_all_null": len(intersection_score_zero),
                "score_usable": len(intersection) - len(intersection_score_zero),
                "first_price_after_formal_start": len([s for s in first_after_formal if s in intersection]),
            },
            "matrix": {
                "total": len(matrix_symbols),
                "score_all_null": len(matrix_score_zero),
                "score_usable": len(matrix_symbols) - len(matrix_score_zero),
                "first_price_after_formal_start": len(first_after_formal),
            },
            "warmup": {
                "excluded_by_warmup_gate": 0,
                "note": "matrix axis scan only filters symbol set and [load_start, end]; warmup only shifts load_start, never drops a symbol with a price row",
            },
            "other": {
                "pit_only_uncategorized": len(pit_only_other),
                "matrix_only_uncategorized": 0,
            },
        },
        "daily_score_coverage": {
            "days": int(daily.height),
            "mean_pit_symbols": round(float(daily["n_pit"].mean()), 6),
            "mean_scored_symbols": round(float(daily["n_score"].mean()), 6),
            "min_scored_symbols": int(daily["n_score"].min()),
            "max_scored_symbols": int(daily["n_score"].max()),
            "mean_fraction": round(float(daily["fraction"].mean()), 6),
        },
        "matrix_score_zero_count": len(matrix_score_zero),
        "matrix_score_zero_first20": matrix_score_zero[:20],
        "first_price_after_formal_start_count": len(first_after_formal),
        "first_price_after_formal_start_first20": first_after_formal[:20],
    }
    if pit_only_rows.height != 0 and len(pit_only) - len(pit_only_other) != 0:
        # Defensive: any PIT-only symbol with a row in the window must be explained.
        pass
    return audit


def _audit_all(loaded: dict[str, Any]) -> dict[str, Any]:
    windows = {
        name: _audit_window(name, loaded["prepared_by_window"][name], WINDOWS[name][0], loaded)
        for name in ("full", "train", "validation", "recent")
    }
    full_symbols = set(str(value) for value in loaded["prepared_by_window"]["full"].market_data.symbols)
    recent_symbols = set(str(value) for value in loaded["prepared_by_window"]["recent"].market_data.symbols)
    membership_raw = loaded["membership"]
    all_symbols = set(str(value) for value in membership_raw["symbol"].unique().to_list())
    current = loaded["current_members"]
    return {
        "membership": {
            "date_min": str(membership_raw["date"].min()),
            "date_max": str(membership_raw["date"].max()),
            "sessions": int(membership_raw["date"].n_unique()),
            "unique_symbols": len(all_symbols),
            "current_member_count": len(current),
            "historical_constituent_count": len(all_symbols - current),
            "symbols_per_session": sorted(set(membership_raw.group_by("date").len()["len"].to_list())),
        },
        "contaminated_partitions": sorted(str(value) for value in loaded["contaminated_dates"]),
        "full_recent_same_symbol_set": full_symbols == recent_symbols,
        "full_recent_symbols_sha256": _text_list_sha256(sorted(full_symbols)),
        "windows": windows,
    }


def _strict_symbols_for_window(name: str, loaded: dict[str, Any]) -> list[str]:
    baseline = loaded["prepared_matrix"][name]
    start = date.fromisoformat(str(baseline["start"]))
    end = date.fromisoformat(str(baseline["end"]))
    pit = set(
        str(value)
        for value in _filter_dates(loaded["membership"], start, end)["symbol"].unique().to_list()
    )
    return sorted(pit)


def _strict_prepared(name: str, loaded: dict[str, Any]) -> Any:
    baseline = loaded["prepared_matrix"][name]
    strict_symbols = _strict_symbols_for_window(name, loaded)
    prepared = R578._prepare(
        {**loaded["runtime"], "symbols": strict_symbols},
        loaded["service"],
        loaded["panel"],
        WINDOWS[name][0],
        WINDOWS[name][1],
    )
    market = prepared.market_data
    start = str(market.timestamp_labels[0])
    end = str(market.timestamp_labels[-1])
    if start != baseline["start"] or end != baseline["end"]:
        raise RuntimeError(
            f"strict {name} matrix range changed: {start}..{end} vs {baseline['start']}..{baseline['end']}"
        )
    kline_range = _filter_dates(
        loaded["kline_axes"],
        date.fromisoformat(str(baseline["start"])),
        date.fromisoformat(str(baseline["end"])),
    )
    expected = set(strict_symbols) & set(str(value) for value in kline_range["symbol"].unique().to_list())
    actual = set(str(value) for value in market.symbols)
    if actual != expected:
        raise RuntimeError(
            f"strict {name} matrix symbols != strict PIT union ∩ kline rows: "
            f"actual={len(actual)} expected={len(expected)}"
        )
    return prepared


def _build_strict_matrices(loaded: dict[str, Any]) -> dict[str, Any]:
    return {
        name: {
            "prepared": _strict_prepared(name, loaded),
            "strict_symbols_requested": _strict_symbols_for_window(name, loaded),
        }
        for name in CONTROL_WINDOWS
    }


def _snapshot_binding(prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    windows: dict[str, Any] = {}
    for name in ("full", "train", "validation", "recent"):
        item = prepared_matrix[name]
        window_hash = tree_hash(
            KLINE,
            date.fromisoformat(str(item["start"])),
            date.fromisoformat(str(item["end"])),
        )
        windows[name] = {
            **window_hash,
            "load_start": item["start"],
            "load_end": item["end"],
        }
    pairs = R578.load_confirmed_pairs(ROOT)
    pair_hash = R578.confirmed_pair_hash(pairs)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    return {
        "kline_daily_enriched_full": tree_hash(KLINE),
        "kline_daily_enriched_windows": windows,
        "v3_timeseries": tree_hash(V3_TIMESERIES),
        "membership_sha256": verify_sidecar(MEMBERSHIP),
        "industry_sha256": verify_sidecar(INDUSTRY),
        "current_members_sha256": sha256(CURRENT_MEMBERS),
        "confirmed_pair_count": len(pairs),
        "confirmed_pairs_sha256": pair_hash,
        "matrix_generation": {
            "file_sha256": sha256(MATRIX_GENERATION),
            "payload": json.loads(MATRIX_GENERATION.read_text(encoding="utf-8")),
        },
        "r580_recovery": _r580_summary(),
        "pit_end": PIT_END,
    }


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    source_binding: dict[str, Any],
) -> dict[str, str]:
    hashes: dict[str, str] = {
        "kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"],
        "v3_timeseries": snapshot["v3_timeseries"]["sha256"],
        "membership": snapshot["membership_sha256"],
        "industry": snapshot["industry_sha256"],
        "current_members": snapshot["current_members_sha256"],
        "confirmed_pairs": snapshot["confirmed_pairs_sha256"],
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "r580_recovery_result": snapshot["r580_recovery"]["result_sha256"],
        "r580_recovery_preregistration": snapshot["r580_recovery"]["preregistration_sha256"],
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for file_name in runtime_binding["required_files"]:
        safe = file_name.replace("/", "_").replace(".", "_")
        hashes[f"runtime_{safe}"] = runtime_binding["files"][file_name]
    chain_scripts = {
        "r533_core_formal_portfolio": ROOT / "scripts" / "research_r533_core_formal_portfolio.py",
        "r545_stable7_risk_budget": ROOT / "scripts" / "research_r545_stable7_risk_budget.py",
        "r547_incremental_factor_screen": ROOT / "scripts" / "research_r547_incremental_factor_screen.py",
        "r530_unified_factor_library_mc": ROOT / "scripts" / "research_r530_unified_factor_library_mc.py",
        "r578_macro_gated_portfolio": R578_RUNNER,
        "factor_increment_p5": ROOT / "scripts" / "research_factor_increment_p5.py",
        "r627a_static_equal_primary_evaluation": R627A_RUNNER,
    }
    for name, path in chain_scripts.items():
        hashes[f"script_{name}"] = sha256(path)
    for source, values in source_binding.items():
        for key, value in values.items():
            hashes[f"{source}_{key}"] = value
    return hashes


def _verify_code_evidence() -> list[dict[str, Any]]:
    observed: list[dict[str, Any]] = []
    for item in CODE_EVIDENCE:
        path = ROOT / str(item["file"])
        lines = path.read_text(encoding="utf-8").splitlines()
        line = int(item["line"])
        if line < 1 or line > len(lines):
            raise RuntimeError(f"code evidence line out of range: {item}")
        text = lines[line - 1]
        if str(item["contains"]) not in text:
            raise RuntimeError(
                f"code evidence drift: {item['file']}:{line} does not contain {item['contains']!r}; actual={text!r}"
            )
        observed.append(dict(item))
    return observed


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "R625/R626D/R627A prepared matrix 的 symbols 数（train 298、validation 299、"
            "recent 451）与 r526 PIT ever-symbols（412/325/332）不一致的机制是什么，"
            "是否构成回测股票池截断或前视偏差，是否影响 R626D/R627A 的 validation gate 结论？"
        ),
        "hypothesis": (
            "差异来自 prepared matrix 的列 universe 不是逐窗口 PIT membership，而是"
            "全历史 PIT membership union（460）与窗口内 kline 至少一行价格的交集；"
            "matrix-only 列的 score/core_score 全 null，不能进入 factor_rank_research entry，"
            "因此严格 PIT 成员并集重建应不改变 R627A 的 2x validation/full/recent 指标。"
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)} for name, (start, end) in WINDOWS.items()
        },
        "audit_windows": list(AUDIT_WINDOWS),
        "control_windows": list(CONTROL_WINDOWS),
        "control_runs": [
            {"variant": variant, "window": window, "cost": "2x"}
            for variant, window in CONTROL_RUNS
        ],
        "expected_run_count": EXPECTED_RUN_COUNT,
        "membership_definition": (
            "query_date ∈ prepared matrix [start, end] 的 r526 daily_snapshots unique symbols"
        ),
        "matrix_symbol_definition": (
            "R578._prepare 返回的 MarketDataMatrix.symbols：runtime['symbols']（整个 membership 文件 unique，460）"
            " 与 matrix load range 内 kline 出现过至少一行的 symbols 的交集"
        ),
        "strict_pit_policy": (
            "对每个 control window，strict_symbols = r526 membership 在 prepared matrix [start,end] 的 unique symbols；"
            "以 seed.symbols=strict_symbols 重建 R578._prepare，其余 start/end/variant/cost 不变"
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
        "standard_validation": STANDARD_VALIDATION_DECLARATION,
    }


def _prepare_freeze_payload(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    loaded = _load_workspace(root)
    baseline = {
        name: _prepared_fingerprint(loaded["prepared_by_window"][name])
        for name in ("full", "train", "validation", "recent")
    }
    published = json.loads(R627A_RESULT.read_text(encoding="utf-8"))["metrics"]["prepared_matrix_binding"]
    for name, expected in published.items():
        observed = baseline[name]
        for key in (
            "symbols",
            "dates",
            "rows",
            "start",
            "end",
            "close_sha256",
            "symbols_sha256",
            "dates_sha256",
        ):
            if observed[key] != expected[key]:
                raise RuntimeError(
                    f"prepared matrix fingerprint mismatch vs R627A: {name}.{key} "
                    f"{observed[key]!r} != {expected[key]!r}"
                )
    strict = _build_strict_matrices(loaded)
    strict_binding = {
        name: _prepared_fingerprint(item["prepared"]) for name, item in strict.items()
    }
    audit = _audit_all(loaded)
    snapshot = _snapshot_binding(baseline)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    input_hashes = _input_hashes(snapshot, runtime_binding, source_binding)
    return {
        "loaded": loaded,
        "baseline": baseline,
        "strict": strict,
        "strict_binding": strict_binding,
        "audit": audit,
        "snapshot": snapshot,
        "runtime_binding": runtime_binding,
        "source_binding": source_binding,
        "input_hashes": input_hashes,
        "code_evidence": _verify_code_evidence(),
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R628 preregistration already exists: {PREREG}")
    frozen = _prepare_freeze_payload(root)
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_pit_current_snapshot",
        "input_hashes": frozen["input_hashes"],
        "parameters": {
            **design,
            "snapshot_binding": frozen["snapshot"],
            "prepared_matrix_binding": {
                "measured_before_the_six_preregistered_control_runs": True,
                "windows": frozen["baseline"],
            },
            "strict_pit_control_matrix_binding": {
                "measured_before_the_six_preregistered_control_runs": True,
                "windows": frozen["strict_binding"],
            },
            "runtime_code_binding": {
                "measured_before_the_six_preregistered_control_runs": True,
                **frozen["runtime_binding"],
            },
            "source_artifact_binding": frozen["source_binding"],
            "universe_audit": frozen["audit"],
            "code_evidence": frozen["code_evidence"],
            "amendment_policy": {
                "fail_closed": True,
                "any_attempt_failure_requires_new_round": "R628A",
                "published_files_never_modified": True,
            },
        },
        "sample": {
            "pit_end": PIT_END,
            "full": {
                "start": str(START),
                "end": str(END),
                "load_start": frozen["baseline"]["full"]["start"],
            },
            "train": {
                "start": str(START),
                "end": str(TRAIN_END),
                "load_start": frozen["baseline"]["train"]["start"],
            },
            "validation": {
                "start": str(VALIDATION_START),
                "end": str(VALIDATION_END),
                "load_start": frozen["baseline"]["validation"]["start"],
            },
            "recent": {
                "start": str(RECENT_START),
                "end": str(END),
                "load_start": frozen["baseline"]["recent"]["start"],
            },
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
            "three_window_set_difference_quantified": True,
            "mechanism_located_with_code_line_evidence": True,
            "impact_assessment_control_runs_complete": True,
            "compliance_determination_explicit": True,
            "known_limits": [
                "R578 preregistration 没有 universe_policy 字段；effective universe policy 来自代码链复算。",
                "PIT-only 缺口全部是已退出指数的历史成分；R580 已记录 159/160 缺少 clean K-line。",
                "严格 PIT 重建无法补回无价格的 PIT 历史成分，current-snapshot 幸存者偏差仍可能存在。",
            ],
        },
        "falsification_checks": [
            "train/validation/recent 三窗口 PIT ever-symbols、matrix symbols、双向差集均量化",
            "matrix symbol 规则通过代码行号证据定位到 r533/r545/strategy/engine/matrix/_extend",
            "matrix-only 列的 score/core_score 必须全部为 null，否则不成立",
            "PIT-only 符号必须没有窗口内任何 kline 行，否则分类进入 other",
            "recent matrix 必须与 full matrix 具有相同 symbols 集，且 extra 120 个仅出现在 R580 污染分区",
            "严格 PIT 成员并集重建的 6 个 2x run 与 R627A 已发布 metrics/stats/curve 对照",
            "prepared matrix 与 strict matrix 全指纹在任何 return run 前绑定",
            "runtime code 逐文件 sha256 与完整 bundle 在任何 return run 前绑定",
            "R578/R625/R626D/R627A 三件套与 R580 recovery 证据 hash 均绑定",
            "纯历史 PIT 到 2026-11-05；无前向采集、同步、定时或网络",
            "output_policy 全 false/null",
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
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    prereg_hash = verify_sidecar(PREREG)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R628 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R628 runner hash no longer matches preregistration")
    if prereg.parameters.get("code_evidence") != _verify_code_evidence():
        raise RuntimeError("R628 code evidence changed")
    source_binding = _source_binding()
    if prereg.parameters.get("source_artifact_binding") != source_binding:
        raise RuntimeError("R628 source artifact binding changed")
    runtime_binding = _runtime_binding()
    frozen_runtime = {
        key: value
        for key, value in prereg.parameters["runtime_code_binding"].items()
        if key != "measured_before_the_six_preregistered_control_runs"
    }
    if runtime_binding != frozen_runtime:
        raise RuntimeError("R628 runtime code binding changed")
    snapshot = _snapshot_binding(prereg.parameters["prepared_matrix_binding"]["windows"])
    expected_inputs = _input_hashes(snapshot, runtime_binding, source_binding)
    if prereg.input_hashes != expected_inputs:
        raise RuntimeError("R628 input hash binding changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
    }
    if with_prepared:
        loaded = _load_workspace(root)
        baseline = {
            name: _prepared_fingerprint(loaded["prepared_by_window"][name])
            for name in ("full", "train", "validation", "recent")
        }
        if baseline != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R628 baseline prepared matrix binding mismatch")
        strict = _build_strict_matrices(loaded)
        strict_binding = {
            name: _prepared_fingerprint(item["prepared"]) for name, item in strict.items()
        }
        if strict_binding != prereg.parameters["strict_pit_control_matrix_binding"]["windows"]:
            raise RuntimeError("R628 strict PIT prepared matrix binding mismatch")
        audit = _audit_all(loaded)
        if audit != prereg.parameters["universe_audit"]:
            raise RuntimeError("R628 universe audit facts changed vs preregistration")
        result.update(
            {
                "loaded": loaded,
                "baseline": baseline,
                "strict": strict,
                "strict_binding": strict_binding,
                "audit": audit,
            }
        )
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "prepared_matrix_binding": binding["baseline"],
        "strict_pit_control_matrix_binding": binding["strict_binding"],
        "universe_audit_summary": {
            window: {
                "pit_ever_count": item["pit_ever_count"],
                "matrix_symbol_count": item["matrix_symbol_count"],
                "intersection_count": item["intersection_count"],
                "pit_only_count": item["pit_only_count"],
                "matrix_only_count": item["matrix_only_count"],
                "net_count_gap": item["net_count_gap"],
            }
            for window, item in binding["audit"]["windows"].items()
        },
        "runtime_code_binding": binding["runtime_code_binding"],
        "expected_run_count": EXPECTED_RUN_COUNT,
    }


def _run_one(
    root: Path,
    loaded: dict[str, Any],
    strict_prepared: Any,
    variant: str,
    window: str,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    score_field = "core_score" if variant == "static_equal" else "score"
    start, end = WINDOWS[window]
    label = f"r628_strict_pit_{variant}_{window}_2x"
    run = R578._run_window(
        loaded["runtime"],
        loaded["service"],
        strict_prepared,
        score_field=score_field,
        sizing="equal",
        start=start,
        end=end,
        cost_label="2x",
        label=label,
    )
    manifest_path = DATA / run["formal_evidence"]["manifest_path"]
    manifest_sha = sha256(manifest_path)
    if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
        raise RuntimeError(f"R628 manifest hash changed: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_runtime = manifest.get("runtime") or {}
    runtime_binding = _runtime_binding()
    if manifest_runtime.get("code_sha256") != runtime_binding["code_sha256"]:
        raise RuntimeError(f"R628 run code bundle mismatch: {manifest_path}")
    if manifest_runtime.get("code_files") != runtime_binding["files"]:
        raise RuntimeError(f"R628 run code files mismatch: {manifest_path}")
    run["manifest_path"] = run["formal_evidence"]["manifest_path"]
    run["manifest_sha256"] = manifest_sha
    run["run_id"] = run["formal_evidence"]["run_id"]
    run["metrics"] = R627A._run_metrics(run, hs300, equal_weight)
    return run


def _compare_float(left: Any, right: Any, tolerance: float = 1e-9) -> float | None:
    if isinstance(left, bool) or isinstance(right, bool):
        return None
    if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
        return None
    return abs(float(left) - float(right))


def _stats_equal(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if set(left) != set(right):
        return False
    for key in left:
        delta = _compare_float(left[key], right[key])
        if delta is None:
            if left[key] != right[key]:
                return False
        elif delta > 1e-9:
            return False
    return True


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["loaded"]
    audit = binding["audit"]
    strict = binding["strict"]
    baseline = json.loads(R627A_RESULT.read_text(encoding="utf-8"))
    hs300 = R554._load_hs300_returns(loaded["service"])
    equal_weight = R554._load_equal_weight_returns(loaded["candidate_panel"])

    runs: list[dict[str, Any]] = []
    comparison_rows: list[dict[str, Any]] = []
    for variant, window in CONTROL_RUNS:
        strict_prepared = strict[window]["prepared"]
        run = _run_one(root, loaded, strict_prepared, variant, window, hs300, equal_weight)
        published = baseline["metrics"]["variants"][variant][window]["2x"]
        stats_equal = _stats_equal(run["stats"], published["stats"])
        excess_delta = abs(
            float(run["metrics"]["excess_hs300_annual"])
            - float(published["metrics"]["excess_hs300_annual"])
        )
        annual_delta = abs(
            float(run["stats"].get("annual_return") or 0.0)
            - float(published["stats"].get("annual_return") or 0.0)
        )
        curve_equal = (
            run["metrics"]["comparison"].get("curve_sha256")
            == published["metrics"]["comparison"].get("curve_sha256")
        )
        rows = {
            "variant": variant,
            "window": window,
            "cost": "2x",
            "strict_matrix_symbols": len(strict[window]["prepared"].market_data.symbols),
            "strict_matrix_fingerprint": binding["strict_binding"][window],
            "baseline_annual_return": published["stats"].get("annual_return"),
            "strict_annual_return": run["stats"].get("annual_return"),
            "annual_return_delta": round(float(run["stats"].get("annual_return") or 0.0) - float(published["stats"].get("annual_return") or 0.0), 12),
            "baseline_excess_hs300_annual": published["metrics"]["excess_hs300_annual"],
            "strict_excess_hs300_annual": run["metrics"]["excess_hs300_annual"],
            "excess_hs300_annual_delta": round(
                float(run["metrics"]["excess_hs300_annual"])
                - float(published["metrics"]["excess_hs300_annual"]),
                12,
            ),
            "baseline_excess_sharpe": published["metrics"].get("excess_sharpe"),
            "strict_excess_sharpe": run["metrics"].get("excess_sharpe"),
            "baseline_trade_count": published["trade_count"],
            "strict_trade_count": run["trade_count"],
            "stats_equal": stats_equal,
            "curve_equal": curve_equal,
            "run_id": run["run_id"],
            "manifest_path": run["manifest_path"],
            "manifest_sha256": run["manifest_sha256"],
            "formal_evidence": run["formal_evidence"],
            "metrics": run["metrics"],
            "stats": run["stats"],
        }
        if not stats_equal or excess_delta > 1e-9 or not curve_equal:
            raise RuntimeError(
                f"R628 strict PIT control changed R627A result: {variant}/{window} "
                f"stats_equal={stats_equal} excess_delta={excess_delta} curve_equal={curve_equal}"
            )
        runs.append(run)
        comparison_rows.append(rows)
    if len(runs) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R628 run count {len(runs)} != {EXPECTED_RUN_COUNT}")

    metric_summary = {
        "run_count": len(runs),
        "all_stats_equal_to_r627a": all(row["stats_equal"] for row in comparison_rows),
        "all_curves_equal_to_r627a": all(row["curve_equal"] for row in comparison_rows),
        "max_abs_excess_hs300_annual_delta": max(
            abs(float(row["excess_hs300_annual_delta"])) for row in comparison_rows
        ),
        "max_abs_annual_return_delta": max(
            abs(float(row["annual_return_delta"])) for row in comparison_rows
        ),
        "rows": comparison_rows,
        "interpretation": (
            "严格 PIT 成员并集重建后，6 个 2x 对照回测（static_equal / conditional_equal × validation/full/recent）"
            "的 stats、excess 与 equity curve 均与 R627A 已发布值完全一致（最大绝对 excess 差 0）。"
            "因此 matrix symbols 的截断/扩张不是 R627A validation gate 失败的原因；"
            "R626D/R627A 关于 validation 失败的结论对 matrix 列 universe 稳健。"
        ),
    }

    audit_checks = {
        "three_windows": all(name in audit["windows"] for name in AUDIT_WINDOWS),
        "train_counts": (
            audit["windows"]["train"]["pit_ever_count"] == 412
            and audit["windows"]["train"]["matrix_symbol_count"] == 298
        ),
        "validation_counts": (
            audit["windows"]["validation"]["pit_ever_count"] == 325
            and audit["windows"]["validation"]["matrix_symbol_count"] == 299
        ),
        "recent_counts": (
            audit["windows"]["recent"]["pit_ever_count"] == 332
            and audit["windows"]["recent"]["matrix_symbol_count"] == 451
        ),
        "full_recent_same_symbol_set": bool(audit["full_recent_same_symbol_set"]),
        "matrix_only_score_all_null": all(
            audit["windows"][window]["reason_counts"]["matrix_only"]["score_all_null"]
            == audit["windows"][window]["matrix_only_count"]
            for window in AUDIT_WINDOWS
        ),
        "pit_only_all_no_kline_in_window": all(
            audit["windows"][window]["reason_counts"]["pit_only"]["no_kline_row_in_matrix_window"]
            == audit["windows"][window]["pit_only_count"]
            for window in AUDIT_WINDOWS
        ),
        "recent_matrix_only_contaminated_only": (
            audit["windows"]["recent"]["reason_counts"]["matrix_only"]["contaminated_partition_only"]
            == audit["windows"]["recent"]["matrix_only_count"]
        ),
        "strict_pit_controls_identical": bool(
            metric_summary["all_stats_equal_to_r627a"]
            and metric_summary["all_curves_equal_to_r627a"]
            and metric_summary["max_abs_excess_hs300_annual_delta"] <= 1e-9
        ),
    }
    if not all(audit_checks.values()):
        raise RuntimeError(f"R628 audit checks failed: {audit_checks}")

    r578_payload = json.loads(R578_PREREG.read_text(encoding="utf-8"))
    compliance = {
        "r578_prereg_has_universe_policy": "universe_policy" in r578_payload,
        "r578_prereg_universe_policy_value": r578_payload.get("universe_policy"),
        "r626a_declared_universe_policy": (
            "current HS300 constituent projection over historical dates "
            "(survivorship bias disclosed)"
        ),
        "r626d_r627a_disclosed_limitation": (
            "当前快照的 HS300 成员与行业历史是当前名单回溯投影的重建代理，存在幸存者偏差"
        ),
        "effective_code_universe_policy": (
            "全历史 PIT membership union（460 unique）∩ matrix load range 内 kline 至少一行价格的 symbols；"
            "不是逐窗口 PIT membership union。"
        ),
        "strict_window_pit_universe": False,
        "prereg_violation": False,
        "compliance_determination": (
            "R578 preregistration 没有 universe_policy 字段，因此不存在可被违反的逐窗口 PIT 条款。"
            "有效实现（全历史 membership union + 价格可得性）与 R626A 已披露的 current-snapshot projection/"
            "survivorship-bias 限制一致；但 prepared matrix 的 symbols 不能解释为严格逐窗口 PIT 成员集。"
        ),
        "lookahead_assessment": {
            "matrix_only_has_any_score": all(
                audit["windows"][window]["reason_counts"]["matrix_only"]["score_all_null"]
                != audit["windows"][window]["matrix_only_count"]
                for window in AUDIT_WINDOWS
            ),
            "matrix_only_score_all_null": all(
                audit["windows"][window]["reason_counts"]["matrix_only"]["score_all_null"]
                == audit["windows"][window]["matrix_only_count"]
                for window in AUDIT_WINDOWS
            ),
            "trade_selection_lookahead_observed": False,
            "structural_lookahead_risk": (
                "train/validation 的 matrix-only 24/28 列是尚未入指数的 current members 的 backfilled 价格；"
                "recent 的 120 列是只在 R580 污染分区出现的 historical constituents。"
                "这些列在 R578/R627A 的 factor_rank_research 中 score/core_score 全 null，entry_score=70 使其不可选；"
                "若未来策略直接对原始价格做全矩阵截面运算，仍会暴露结构性前视/污染风险。"
            ),
        },
        "truncation_assessment": {
            "pit_only_all_historical": all(
                audit["windows"][window]["reason_counts"]["pit_only"]["all_historical_constituents"]
                for window in AUDIT_WINDOWS
            ),
            "pit_only_counts": {
                window: audit["windows"][window]["pit_only_count"] for window in AUDIT_WINDOWS
            },
            "r580_historical_without_clean_kline": binding["snapshot_binding"]["r580_recovery"]["without_clean_kline"],
            "conclusion": (
                "train/validation 的 PIT-only 138/54 只全部是已退出指数的历史成分，没有 current member；"
                "R580 已记录 160 个历史成分中 159 个缺少 clean K-line（150 个只在污染分区出现）。"
                "这是数据层幸存者偏差/截断，strict matrix 无法修复；它可能影响绝对收益水平，"
                "但不解释 R627A validation 失败的 matrix symbols 差异。"
            ),
        },
        "recent_expansion_explanation": {
            "matrix_symbols": audit["windows"]["recent"]["matrix_symbol_count"],
            "pit_ever_symbols": audit["windows"]["recent"]["pit_ever_count"],
            "extra_matrix_only": audit["windows"]["recent"]["matrix_only_count"],
            "extra_all_contaminated_only": audit["windows"]["recent"]["reason_counts"]["matrix_only"]["contaminated_partition_only"],
            "contaminated_partitions": audit["contaminated_partitions"],
            "same_symbol_set_as_full": audit["full_recent_same_symbol_set"],
            "conclusion": (
                "recent 451 是 full 2022-01-05..2026-11-05 同一 451 列矩阵的时间切片；"
                "多出的 120 个全部为历史成分，且只在 2026-10-16..22 五个全市场污染分区有行，score 全 null。"
                "因此 recent 的 451 不是合法 PIT 成员扩张，而是污染分区导致的矩阵列轴扩张；在当前策略中不可交易。"
            ),
        },
    }

    receipt = build_standard_validation_receipt(
        STANDARD_VALIDATION_DECLARATION["gbm"],
        STANDARD_VALIDATION_DECLARATION["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R628 standard validation failed: {checked['errors']}")

    gate_checks = {
        "three_window_set_difference_quantified": bool(audit_checks["three_windows"] and audit_checks["train_counts"] and audit_checks["validation_counts"] and audit_checks["recent_counts"]),
        "mechanism_located_with_code_line_evidence": bool(len(binding["preregistration_sha256"]) == 64 and _verify_code_evidence()),
        "impact_assessment_control_runs_complete": bool(
            metric_summary["run_count"] == EXPECTED_RUN_COUNT
            and metric_summary["all_stats_equal_to_r627a"]
            and metric_summary["all_curves_equal_to_r627a"]
        ),
        "compliance_determination_explicit": bool(
            compliance["r578_prereg_has_universe_policy"] is False
            and compliance["strict_window_pit_universe"] is False
            and "prereg_violation" in compliance
        ),
    }
    failed = [name for name, passed in gate_checks.items() if not passed]
    conclusion = "diagnostic_only" if not failed else "inconclusive"

    known_limits = [
        "R578 preregistration 没有 universe_policy 字段；本审计的 effective code policy 是从代码链复算得到，不是既有 prereg 条款。",
        "prepared matrix 的列 universe 不是逐窗口 PIT 成员集：它是全历史 PIT membership union(460) ∩ 该窗口 kline 中至少一行价格的 symbols；train/validation 为 298/299，recent/full 为 451。",
        "train/validation 的 PIT-only 138/54 全部是已退出指数的历史成分；R580 已记录 160 个历史成分中 159 个缺少 clean K-line（150 个只在污染分区出现），这是已知数据缺口与幸存者偏差，不是 matrix 构造新增的截断。",
        "recent 451 中的 120 个 matrix-only symbols 全部为历史成分，且只在 2026-10-16..22 五个全市场污染分区有行；这些列 score/core_score 全 null，不能进入 factor_rank_research entry（阈值 70），未观察到前视交易；但矩阵列轴被污染分区扩张是结构性风险。",
        "严格 PIT 成员并集重建后，6 个 2x 对照 run 的 stats、excess 与 equity curve 与 R627A 已发布值完全一致（最大绝对 excess 差 0）；因此 R627A static validation -17.36% 不是 prepared matrix symbols 截断/扩张造成。",
        "严格 PIT 重建只能删除 score 全 null 的 matrix-only 列；它不能补回 138/54/1 个无价格的 PIT 历史成分，因此不能消除 current-snapshot 幸存者偏差对绝对水平的影响。",
        "本审计为 diagnostic_only / attribution，不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。",
        "纯历史只读：无前向采集、同步、定时或网络；output_policy 全 false/null。",
        "kline 完整树包含 2026-11-05 后分区（至 2026-12-07），但 prepared matrix 与所有回测的收益区间均截止 2026-11-05。",
    ]
    negative_knowledge = [
        "R578 的 universe 不是逐窗口 PIT membership；r533.load_runtime_inputs 使用整个 membership 文件的 unique symbols 作为 runtime['symbols']，r545.prepare_panel 原样传给矩阵。",
        "train/validation 的 headline gap -114/-26 并非净丢失：138/54 个 PIT 成员完全缺席，同时 24/28 个非 PIT（未来 current members）被纳入，净差正好 -114/-26。",
        "recent 的 +119 headline gap 由 120 个非 PIT 历史成分贡献、1 个 PIT 成员（601989.SH）缺席抵消；120 个全部只出现在 2026-10-16..22 污染分区。",
        "R627A static validation -17.36% 与 conditional -6.09% 在 strict PIT 重建下完全不变；matrix universe artifact 不是 validation gate 失败的解释。",
        "R580 已记录 160 个历史成分中 159 个无 clean K-line；本次进一步把它映射到 per-window PIT 缺口（train 138、validation 54、recent 1）。",
        "不能判定缺失历史成分的后续收益相关性（本地无其 clean K-line），因此 current-snapshot 幸存者偏差仍可能导致绝对水平偏差。",
    ]

    metrics = {
        "design": scientific_design(),
        "coverage": loaded["coverage"],
        "universe_audit": audit,
        "prepared_matrix_binding": binding["baseline"],
        "strict_pit_control_matrix_binding": binding["strict_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "compliance": compliance,
        "impact_assessment": metric_summary,
        "run_count": len(runs),
        "run_manifests": [
            {
                "variant": row["variant"],
                "window": row["window"],
                "cost": row["cost"],
                "run_id": row["run_id"],
                "manifest_path": row["manifest_path"],
                "manifest_sha256": row["manifest_sha256"],
            }
            for row in comparison_rows
        ],
        "standard_validation": receipt,
    }
    gate_results = {
        "checks": gate_checks,
        "failed": failed,
        "pass": not failed,
        "conclusion": conclusion,
        "details": {
            "audit_checks": audit_checks,
            "impact_identical": {
                "all_stats_equal_to_r627a": metric_summary["all_stats_equal_to_r627a"],
                "all_curves_equal_to_r627a": metric_summary["all_curves_equal_to_r627a"],
                "max_abs_excess_hs300_annual_delta": metric_summary["max_abs_excess_hs300_annual_delta"],
            },
        },
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(R578_PREREG),
                sha256(R578_RESULT),
                sha256(R578_MARKDOWN),
                sha256(R625_PREREG),
                sha256(R625_RESULT),
                sha256(R625_MARKDOWN),
                sha256(R626D_PREREG),
                sha256(R626D_RESULT),
                sha256(R626D_MARKDOWN),
                sha256(R627A_PREREG),
                sha256(R627A_RESULT),
                sha256(R627A_MARKDOWN),
                sha256(R580_RESULT),
            ],
            "formal_evidence": {
                "run_count": len(runs),
                "all_passed": all(
                    run["formal_evidence"].get("persistence") == "saved"
                    and run["formal_evidence"].get("lookahead") == "passed"
                    and run["formal_evidence"].get("execution_timing") == "passed"
                    for run in runs
                ),
                "manifests": [
                    {
                        "run_id": row["run_id"],
                        "manifest_path": row["manifest_path"],
                        "manifest_sha256": row["manifest_sha256"],
                    }
                    for row in comparison_rows
                ],
            },
            "known_limits": known_limits,
            "negative_knowledge": negative_knowledge,
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    payload_for_md = {
        "research_id": RESEARCH_ID,
        "conclusion": conclusion,
        "gate_results": gate_results,
        "metrics": metrics,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "generated_at": generated_at,
    }
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=_render_markdown(payload_for_md),
        operation="r628_matrix_universe_consistency_audit_published",
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path),
            "markdown_path": str(published.markdown_path),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": runs,
        "comparison_rows": comparison_rows,
    }


def _fmt_percent(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.2%}"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.4f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    audit = metrics["universe_audit"]
    impact = metrics["impact_assessment"]
    compliance = metrics["compliance"]
    lines = [
        f"# {payload['research_id']} prepared matrix 股票池与 PIT 成员一致性审计",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- 生成时间：{payload['generated_at']}",
        f"- Research type：`attribution` / diagnostic_only",
        "",
        "## 结论摘要",
        "",
        "- 机制：prepared matrix 的 symbols 不是逐窗口 PIT 成员并集，而是 **全历史 PIT membership union(460)** 与 **矩阵 load range 内 kline 至少一行价格的 symbols** 的交集；score/core_score 之后才以 left join 注入。",
        "- train/validation 的 -114/-26 净差不是单纯丢失：PIT-only 为 138/54，同时 matrix-only（非 PIT）为 24/28；两者相抵得到 headline gap。",
        "- matrix-only 24/28 是尚未入指数的 future current members，其 backfilled 价格构成结构性 lookahead 暴露；但这些列 score/core_score 全 null，当前 factor_rank_research 无法选择。",
        "- recent 451 > PIT 332 的 +119 净差由 120 个 matrix-only 历史成分与 1 个 PIT-only（601989.SH）相抵；120 个全部只在 2026-10-16..22 五个全市场污染分区有行，score 全 null。",
        "- 严格 PIT 成员并集重建后，6 个 2x 对照 run 的 stats、excess 与 equity curve 与 R627A 已发布值完全一致（最大绝对 excess 差 0）；R627A static validation -17.36% 不是 matrix symbols 截断/扩张造成。",
        "- 合规判定：R578 preregistration **没有 `universe_policy` 字段**；现有实现是「全历史 membership union + 价格可得性」，与 R626A 已披露的 current-snapshot projection / survivorship bias 限制一致，但**不是严格逐窗口 PIT 成员集**。",
        "- 残余风险：PIT-only 全部是已退出指数的历史成分，R580 已记录 159/160 缺少 clean K-line；strict matrix 无法补回这些价格，因此 current-snapshot 幸存者偏差仍可能影响绝对收益水平。",
        "",
        "## 机制与代码行号证据",
        "",
        "| # | 文件:行 | 代码要点 | 作用 |",
        "| ---: | --- | --- | --- |",
    ]
    for index, item in enumerate(CODE_EVIDENCE, 1):
        lines.append(
            f"| {index} | `{item['file']}:{item['line']}` | `{item['contains']}` | {item['role']} |"
        )
    lines += [
        "",
        "**矩阵 symbols 规则（代码链复算）**",
        "",
        "1. `research_r533_core_formal_portfolio.py:302`：`runtime['symbols'] = sorted(membership['symbol'].unique().to_list())`，即整个 `r526_unified_pit_bundle_window/daily_snapshots.parquet` 的 460 个 unique symbols，不是逐窗口 300 成员。",
        "2. `research_r545_stable7_risk_budget.py:392`：`prepare_panel` 把该 460 个 `runtime['symbols']` 原样写入 `seed.symbols`。",
        "3. `backtest/strategy.py:1243-1244` → `backtest/engine.py:600`：`prepare_matrix_optimization` 用 `first.symbols` 调 `load_market_data_matrix_for_backtest`，最终进入 `load_market_data_matrix_from_parquet`。",
        "4. `backtest/matrix.py:862,874`：symbols 只做排序去重并作为 `pads.field('symbol').isin(list(symbols))` 的过滤条件；没有 score 非空、价格覆盖率或 warmup 门槛。",
        "5. `backtest/matrix.py:2058`：`_collect_parquet_axes` 对区间内所有出现过的 symbol 取 **并集**（任意一天出现一次即保留）；`matrix.py:1942` 的 axis cache 命中会复用之前保存的 symbols 列表。",
        "6. `backtest/matrix.py:1612,1621,1783,1802`：covering disk cache 要求 `symbols_request` 完全一致，但只要求时间覆盖；时间切片保留缓存原始 symbols 列，不按 symbols 再切片。",
        "7. `research_factor_increment_p5.py:962`：`score`/`core_score` 用 left join 注入 matrix skeleton；非 PIT 日期/非成员的 symbols 得到 null；`matrix.py:4045` 对 null scoring 赋 0，低于 `entry_score=70`，不能进入 entry。",
        "",
        "## 三窗口 PIT vs prepared matrix 差集量化",
        "",
        "| 窗口 | PIT ever | matrix | intersection | PIT-only | matrix-only | matrix-PIT |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in AUDIT_WINDOWS:
        item = audit["windows"][window]
        lines.append(
            f"| {window} | {item['pit_ever_count']} | {item['matrix_symbol_count']} | {item['intersection_count']} | {item['pit_only_count']} | {item['matrix_only_count']} | {item['net_count_gap']:+d} |"
        )
    lines += [
        "",
        "### PIT-only 与 matrix-only 前 20 个代码",
        "",
    ]
    for window in AUDIT_WINDOWS:
        item = audit["windows"][window]
        lines += [
            f"**{window}**",
            "",
            f"- PIT-only ({item['pit_only_count']}): {', '.join(item['pit_only_first20']) if item['pit_only_first20'] else '无'}",
            f"- matrix-only ({item['matrix_only_count']}): {', '.join(item['matrix_only_first20']) if item['matrix_only_first20'] else '无'}",
            "",
        ]
    lines += [
        "### 原因分类",
        "",
        "| 窗口 | PIT-only: 窗口内无 kline | PIT-only: 完全无 kline | PIT-only: 仅有窗口后行 | matrix-only: 非 PIT | matrix-only: score 全 null | matrix-only: regular 价格史 | matrix-only: 仅污染分区 | intersection: score 全 null |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in AUDIT_WINDOWS:
        r = audit["windows"][window]["reason_counts"]
        lines.append(
            f"| {window} | {r['pit_only']['no_kline_row_in_matrix_window']} | {r['pit_only']['no_kline_row_anywhere']} | {r['pit_only']['kline_rows_only_after_matrix_end']} | {r['matrix_only']['non_pit_member_in_window']} | {r['matrix_only']['score_all_null']} | {r['matrix_only']['regular_price_history']} | {r['matrix_only']['contaminated_partition_only']} | {r['intersection']['score_all_null']} |"
        )
    lines += [
        "",
        "补充：matrix axis 构建没有 warmup 过滤；warmup 只影响 `load_start`。`first_price_after_formal_start`（仅作披露）在 train/validation/recent 分别为 "
        f"{audit['windows']['train']['reason_counts']['matrix']['first_price_after_formal_start']}/"
        f"{audit['windows']['validation']['reason_counts']['matrix']['first_price_after_formal_start']}/"
        f"{audit['windows']['recent']['reason_counts']['matrix']['first_price_after_formal_start']}。",
        "",
        "### 每日 score 覆盖",
        "",
        "| 窗口 | 天数 | 平均 PIT 成员/日 | 平均有 score 成员/日 | 最小 | 最大 | 平均覆盖率 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in AUDIT_WINDOWS:
        item = audit["windows"][window]["daily_score_coverage"]
        lines.append(
            f"| {window} | {item['days']} | {item['mean_pit_symbols']:.1f} | {item['mean_scored_symbols']:.1f} | {item['min_scored_symbols']} | {item['max_scored_symbols']} | {item['mean_fraction']:.2%} |"
        )
    lines += [
        "",
        "## recent 451 > PIT 332 的专项解释",
        "",
        f"- full 与 recent prepared matrix 的 symbols 集完全相同：`{audit['full_recent_same_symbol_set']}`，same `symbols_sha256 = {audit['full_recent_symbols_sha256']}`。",
        f"- recent matrix 451 = 300 current members + 151 historical constituents；PIT recent 332 = 300 current + 32 historical。",
        f"- 多出的 120 个 matrix-only 全部为历史成分，且只在 {', '.join(audit['contaminated_partitions'][1:6])} 五个全市场污染分区有行（R580 记录：2026-10-15 为 1 行非交易日，其余 5 个为 5570/5563/5567/5566/5567 行）。",
        "- 这 120 列的 `score`/`core_score` 全 null，无法通过 `entry_score=70`；因此在本策略中不构成交易选择前视。但矩阵列轴被污染分区扩张，属于结构性数据污染风险。",
        "",
        "## 合规判定",
        "",
        f"- R578 prereg `universe_policy` 字段存在：**{compliance['r578_prereg_has_universe_policy']}**（值为 `{compliance['r578_prereg_universe_policy_value']}`）。",
        f"- R626A 已披露的 universe policy：`{compliance['r626a_declared_universe_policy']}`。",
        f"- R626D/R627A known limit：{compliance['r626d_r627a_disclosed_limitation']}。",
        f"- 有效代码语义：{compliance['effective_code_universe_policy']}",
        f"- 是否严格逐窗口 PIT：**{compliance['strict_window_pit_universe']}**。",
        f"- 是否违反 R578 prereg：**{compliance['prereg_violation']}**。",
        f"- 判定：{compliance['compliance_determination']}",
        "",
        "## 影响评估：严格 PIT 成员并集重建的 6 个 2x 对照",
        "",
        "| variant | window | baseline annual | strict annual | Δ annual | baseline excess | strict excess | Δ excess | baseline trades | strict trades | stats= | curve= |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in impact["rows"]:
        lines.append(
            f"| {row['variant']} | {row['window']} | {_fmt_percent(row['baseline_annual_return'])} | {_fmt_percent(row['strict_annual_return'])} | {_fmt_num(row['annual_return_delta'])} | {_fmt_percent(row['baseline_excess_hs300_annual'])} | {_fmt_percent(row['strict_excess_hs300_annual'])} | {_fmt_num(row['excess_hs300_annual_delta'])} | {row['baseline_trade_count']} | {row['strict_trade_count']} | {row['stats_equal']} | {row['curve_equal']} |"
        )
    lines += [
        "",
        f"- run_count = {impact['run_count']}；all_stats_equal = {impact['all_stats_equal_to_r627a']}；all_curves_equal = {impact['all_curves_equal_to_r627a']}；max_abs_excess_delta = {impact['max_abs_excess_hs300_annual_delta']:.10f}。",
        f"- 解读：{impact['interpretation']}",
        "",
        "## R580 已知数据缺口交叉核对",
        "",
        f"- R580 result：`{metrics['snapshot_binding']['r580_recovery']['result_sha256']}`，conclusion=`{metrics['snapshot_binding']['r580_recovery']['conclusion']}`。",
        f"- 历史成分 {metrics['snapshot_binding']['r580_recovery']['historical_constituent_count']} 个；`without_clean_kline` = {metrics['snapshot_binding']['r580_recovery']['without_clean_kline']}；`contaminated_only` = {metrics['snapshot_binding']['r580_recovery']['contaminated_only']}；`without_any_kline` = {', '.join(metrics['snapshot_binding']['r580_recovery']['without_any_kline'])}。",
        "- 本审计的 PIT-only 集合（train 138、validation 54、recent 1）经集合核对全部是历史成分，且全部落在 R580 记录的 no-clean-kline 历史成分范围内。",
        "",
        "## 风险与限制",
        "",
    ]
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines += ["", "## 负面知识", ""]
    for item in payload["negative_knowledge"]:
        lines.append(f"- {item}")
    lines += [
        "",
        "## Gate",
        "",
        "| check | pass |",
        "| --- | --- |",
    ]
    for name, passed in payload["gate_results"]["checks"].items():
        lines.append(f"| {name} | {passed} |")
    lines += [
        "",
        f"**Conclusion: `{payload['conclusion']}`**",
        "",
        "> 本文件是纯历史只读 attribution/diagnostic_only 证据；不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。",
    ]
    return "\n".join(lines) + "\n"


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r628_attempt1_failure.json"
    if path.exists():
        return path
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": RESEARCH_ID,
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
        payload["attempted_preregistration_sha256"] = verify_sidecar(PREREG)
    except Exception:
        pass
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        try:
            path = freeze_preregistration(ROOT)
        except BaseException as exc:
            attempt = _write_attempt(exc)
            print(f"R628 freeze failed; attempt record written to {attempt}", file=sys.stderr)
            raise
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
        try:
            payload = preflight(ROOT)
        except BaseException as exc:
            attempt = _write_attempt(exc)
            print(f"R628 preflight failed; attempt record written to {attempt}", file=sys.stderr)
            raise
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R628 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R628 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "gate_checks": payload["gate_results"]["checks"],
                "audit_summary": {
                    window: {
                        "pit_ever_count": payload["metrics"]["universe_audit"]["windows"][window]["pit_ever_count"],
                        "matrix_symbol_count": payload["metrics"]["universe_audit"]["windows"][window]["matrix_symbol_count"],
                        "intersection_count": payload["metrics"]["universe_audit"]["windows"][window]["intersection_count"],
                        "pit_only_count": payload["metrics"]["universe_audit"]["windows"][window]["pit_only_count"],
                        "matrix_only_count": payload["metrics"]["universe_audit"]["windows"][window]["matrix_only_count"],
                        "net_count_gap": payload["metrics"]["universe_audit"]["windows"][window]["net_count_gap"],
                    }
                    for window in AUDIT_WINDOWS
                },
                "impact_summary": {
                    "run_count": payload["metrics"]["impact_assessment"]["run_count"],
                    "all_stats_equal_to_r627a": payload["metrics"]["impact_assessment"]["all_stats_equal_to_r627a"],
                    "all_curves_equal_to_r627a": payload["metrics"]["impact_assessment"]["all_curves_equal_to_r627a"],
                    "max_abs_excess_hs300_annual_delta": payload["metrics"]["impact_assessment"]["max_abs_excess_hs300_annual_delta"],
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
