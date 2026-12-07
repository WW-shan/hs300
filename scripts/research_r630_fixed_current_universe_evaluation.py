#!/usr/bin/env python3
"""R630: 固定当前成分池下的因子与组合重新评估。

纯历史 diagnostic_simulation。固定 2026-12-07 当前 300 成分中在
2022-01-05..2024-12-31（725 sessions）kline 覆盖 >=95% 的 283 只，
明确放弃 historical PIT 声明，重跑 R578 的 conditional_equal 与
static_equal 两 variant，并同时做 primary/control 双向 gate 判定。

不采集、不同步、不定时、不联网、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import statistics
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
from app.research.gate_policy_excess import evaluate_gate_policy_excess  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r630_fixed_current_universe_evaluation_preregistration.json"
)

RESEARCH_ID = "R630"
RUNNER = "scripts/research_r630_fixed_current_universe_evaluation.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r630_fixed_current_universe_evaluation_result.json"
MARKDOWN = RESEARCH / "r630_fixed_current_universe_evaluation_result.md"

KLINE = DATA / "kline_daily_enriched"
KLINE_RAW = DATA / "kline_daily"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
MATRIX_GENERATION = DATA / ".matrix_generation_stock.json"

R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"

R626D_PREREG = RESEARCH / "r626d_r578_current_snapshot_revalidation_preregistration.json"
R626D_RESULT = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.json"
R626D_MARKDOWN = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.md"
R626D_RUNNER = ROOT / "scripts" / "research_r626d_r578_current_snapshot_revalidation.py"

R627A_PREREG = RESEARCH / "r627a_static_equal_primary_evaluation_preregistration.json"
R627A_RESULT = RESEARCH / "r627a_static_equal_primary_evaluation_result.json"
R627A_MARKDOWN = RESEARCH / "r627a_static_equal_primary_evaluation_result.md"
R627A_RUNNER = ROOT / "scripts" / "research_r627a_static_equal_primary_evaluation.py"

R629C_PREREG = RESEARCH / "r629c_coverage_irreparability_and_status_preregistration.json"
R629C_RESULT = RESEARCH / "r629c_coverage_irreparability_and_status_result.json"
R629C_MARKDOWN = RESEARCH / "r629c_coverage_irreparability_and_status_result.md"
R629C_RUNNER = ROOT / "scripts" / "research_r629c_coverage_irreparability_and_status.py"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)

COVERAGE_START = date(2022, 1, 5)
COVERAGE_END = date(2024, 12, 31)
COVERAGE_THRESHOLD = 0.95
EXPECTED_CURRENT_MEMBERS = 300
EXPECTED_ANY_KLINE = 297
EXPECTED_FIXED_SYMBOLS = 283
EXPECTED_EXCLUDED = 17
EXPECTED_ZERO_KLINE = ["001280.SZ", "002294.SZ", "600930.SH"]
EXPECTED_PREPARED_DATES = {
    "full": 1169,
    "train": 725,
    "validation": 265,
    "recent": 338,
}
PIT_END = "2026-11-05"

COSTS_BY_WINDOW: dict[str, tuple[str, ...]] = {
    "full": ("2x", "3x", "5x"),
    "train": ("2x", "3x"),
    "validation": ("2x", "3x"),
    "recent": ("2x", "3x"),
}
WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
VARIANTS = ("conditional_equal", "static_equal")
RUN_MATRIX: tuple[tuple[str, str, tuple[str, ...]], ...] = tuple(
    (variant, window, COSTS_BY_WINDOW[window])
    for variant in VARIANTS
    for window in ("full", "train", "validation", "recent")
)
EXPECTED_RUN_COUNT = sum(len(costs) for _, _, costs in RUN_MATRIX)
assert EXPECTED_RUN_COUNT == 18

SUBPERIODS: tuple[tuple[str, date, date], ...] = (
    ("2022H2", date(2022, 6, 30), date(2022, 12, 31)),
    ("2023", date(2022, 12, 31), date(2023, 12, 31)),
    ("2024", date(2023, 12, 31), date(2024, 12, 31)),
    ("2025", date(2024, 12, 31), date(2025, 12, 31)),
    ("2026YTD", date(2025, 12, 31), END),
)

# R578 原始 15 个 gate 字段（14 条 admission check）。
GATE_DEFINITIONS: dict[str, Any] = {
    "downside_capture_max": 1.0,
    "excess_sharpe_min": 0.4,
    "formal_evidence_required": True,
    "full_beats_static_control": True,
    "full_excess_annual_min": 0.08,
    "max_exposure_pct": 1.0,
    "no_leverage": True,
    "primary_core_excess": True,
    "primary_symmetric_capture_diagnostic": True,
    "recent_beats_static_control": True,
    "recent_excess_annual_positive": True,
    "stress_3x_excess_annual_min": 0.06,
    "upside_capture_min_defensive": 0.0,
    "validation_beats_static_control": True,
    "validation_excess_noise_floor": -0.02,
}
MIRROR_GATE_DEFINITIONS: dict[str, Any] = {
    **GATE_DEFINITIONS,
    "full_beats_conditional_control": GATE_DEFINITIONS["full_beats_static_control"],
    "recent_beats_conditional_control": GATE_DEFINITIONS["recent_beats_static_control"],
    "validation_beats_conditional_control": GATE_DEFINITIONS["validation_beats_static_control"],
}
for key in (
    "full_beats_static_control",
    "recent_beats_static_control",
    "validation_beats_static_control",
):
    MIRROR_GATE_DEFINITIONS.pop(key)

EXPECTED_RUNTIME_CODE = "e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec"
EXPECTED_RUNTIME_REQUIRED_FILES = {
    "backtest/engine.py": "3a8d49293d6c95a810bd8b7f090fbf7a879ce77bb30d0ede80a4ef3032b49625",
    "backtest/strategy.py": "2e8920c4c87655053eee0cd4cbf7f1f0290300a55cc7546afd9e38dd7cc34b75",
    "backtest/matrix.py": "ae5a6ff344c8b1471b6db0f112c430e373139f48add6d964de583c2f80543132",
    "strategy/engine.py": "18039cf4b0d38366f7820a7c84982ed1ed9cde0faccc94729c6b838640552fe5",
    "strategy/scoring.py": "d7619d8434d3dca4a7100f9127d9787598098c8030fa6cd7360ded805f0c7d96",
}

STANDARD_VALIDATION_DECLARATION = {
    "schema_version": 1,
    "suite_version": "v1",
    "gbm": {
        "status": "not_applicable",
        "required": False,
        "reason": "R630 是纯历史固定当前成分池 diagnostic_simulation，不产生新策略声明或 GBM 压力结论。",
    },
    "parameter_mc": {
        "status": "not_applicable",
        "required": False,
        "reason": "无参数搜索；R578 的 73 pair、13 因子权重、宏观阈值与 14 条 gate 全部冻结。",
    },
    "artifacts": [],
}

KNOWN_LIMITS = [
    "R630 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
    "固定池来自 data/hs300/current_members.json（as_of=2026-12-07，source=csindex，fetched_at=2026-12-08T03:17:05+08:00）的 300 只，按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 筛选；297 只有任意行，283 只入选，17 只剔除。",
    "3 只无任何覆盖的当前成员为 001280.SZ 中国铀业、002294.SZ 信立泰、600930.SH 华电新能；另有 14 只因 2022-2024 覆盖不足 95% 剔除，全部为较晚上市或早期样本不足的当前成员。",
    "用当前成分回溯历史存在明确选池前视偏差：2022-2024 期间尚未指数化、后来被剔除或退市的股票不在固定池中；绝对收益/超额不能解释为历史可实现 PIT 收益。",
    "与 R626D/R627A（PIT 池）的逐窗口差值是 universe construction + coverage completeness 的联合效应，不是纯覆盖缺口的因果估计；PIT 缺失成员的历史价格本地不存在，无法补回。",
    "R630 不是 R629C 重开条件 #2 所要求的 forward OOS shadow/paper 证据；它只做固定当前成分池的历史可行性/诊断检验，没有前向 OOS，不构成 active 或生产准入。",
    "Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。",
    "行业历史来自 r526 industry_history 的重建 proxy，不是严格发布时点 vintage；行业中性/行业上限结果对行业分类修订敏感。",
    "R578 的 73-pair 宏观门控、13 因子方向/权重、宏观训练期切分与 14 条 admission gate 阈值全部冻结复用；R630 不调参、不搜索、不放宽任何阈值。",
    "固定池 283 只中 256 只在 2022-01-05..2024-12-31 为 725/725 全覆盖，其余 27 只覆盖 707-724 日（>=95%）；停牌/缺失日由回测引擎按可得数据推进，可能影响交易执行。",
    "R630 的 18 个 run 都通过 run_with_evidence 生成正式回测证据；但结果类型是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。",
    "R578/R626D/R627A/R629C 已发布文件字节保持不变；R630 只新增证据，不修改旧 admission 或旧结论。",
    "若 conditional 未过 gate，失败条目原样保留；若 static 镜像通过而 conditional 不通过，只能说明固定池上 static 相对更优，不构成任何 active 准入。",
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


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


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
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")
R533 = _load_module("research_r533_core_formal_portfolio")


def _runtime_binding() -> dict[str, Any]:
    runtime = runtime_version()
    required = [
        "backtest/engine.py",
        "backtest/strategy.py",
        "backtest/matrix.py",
        "strategy/engine.py",
        "strategy/scoring.py",
    ]
    files = dict(runtime.get("code_files") or {})
    missing = [name for name in required if not files.get(name)]
    if missing:
        raise RuntimeError(f"runtime code binding missing required files: {missing}")
    if runtime.get("code_sha256") != EXPECTED_RUNTIME_CODE:
        raise RuntimeError(f"runtime code bundle changed vs R627A: {runtime.get('code_sha256')}")
    for name, expected in EXPECTED_RUNTIME_REQUIRED_FILES.items():
        if files.get(name) != expected:
            raise RuntimeError(f"runtime code file changed vs R627A: {name}")
    return {
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "code_sha256": runtime.get("code_sha256"),
        "files": files,
        "required_files": required,
    }


def _matrix_generation() -> dict[str, Any]:
    payload = json.loads(MATRIX_GENERATION.read_text(encoding="utf-8"))
    return {
        "state": payload.get("state"),
        "generation": payload.get("generation"),
        "base_generation": payload.get("base_generation"),
        "updated_at_ns": payload.get("updated_at_ns"),
        "range_generations": payload.get("range_generations"),
        "file_sha256": sha256(MATRIX_GENERATION),
    }


def _source_binding() -> dict[str, Any]:
    items = {
        "r578": (R578_PREREG, R578_RESULT, R578_MARKDOWN, R578_RUNNER),
        "r626d": (R626D_PREREG, R626D_RESULT, R626D_MARKDOWN, R626D_RUNNER),
        "r627a": (R627A_PREREG, R627A_RESULT, R627A_MARKDOWN, R627A_RUNNER),
        "r629c": (R629C_PREREG, R629C_RESULT, R629C_MARKDOWN, R629C_RUNNER),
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


def load_current_members(root: Path = ROOT) -> dict[str, Any]:
    path = Path(root) / CURRENT_MEMBERS.relative_to(ROOT)
    payload = json.loads(path.read_text(encoding="utf-8"))
    members = payload.get("members")
    if not isinstance(members, list):
        raise RuntimeError("current_members.json members must be a list")
    names: dict[str, str] = {}
    for row in members:
        if not isinstance(row, dict):
            raise RuntimeError("current_members.json member row must be object")
        symbol = str(row.get("symbol") or "")
        name = str(row.get("name") or "")
        if not symbol or symbol in names:
            raise RuntimeError(f"current_members.json invalid or duplicate symbol: {symbol!r}")
        names[symbol] = name
    count = int(payload.get("count") or 0)
    if count != len(names) or count != EXPECTED_CURRENT_MEMBERS:
        raise RuntimeError(
            f"current member count changed: count={count}, rows={len(names)}, expected={EXPECTED_CURRENT_MEMBERS}"
        )
    return {
        "path": CURRENT_MEMBERS.relative_to(ROOT).as_posix(),
        "sha256": sha256(path),
        "as_of": payload.get("as_of"),
        "source": payload.get("source"),
        "fetched_at": payload.get("fetched_at"),
        "count": count,
        "symbols": sorted(names),
        "names": names,
    }


def _read_axes(root: Path, directory: Path, symbols: list[str], start: date, end: date) -> pl.DataFrame:
    paths = sorted((Path(root) / directory.relative_to(ROOT)).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(directory)
    return (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
        .select("symbol", "date")
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= pl.lit(start))
            & (pl.col("date") <= pl.lit(end))
        )
        .collect()
        .unique()
    )


def build_fixed_universe(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    current = load_current_members(root)
    symbols = current["symbols"]
    enriched = _read_axes(root, KLINE, symbols, COVERAGE_START, COVERAGE_END)
    raw = _read_axes(root, KLINE_RAW, symbols, COVERAGE_START, COVERAGE_END)
    enriched_set = {
        (str(row["symbol"]), str(row["date"])) for row in enriched.iter_rows(named=True)
    }
    raw_set = {(str(row["symbol"]), str(row["date"])) for row in raw.iter_rows(named=True)}
    if enriched_set != raw_set:
        raise RuntimeError(
            "raw/enriched symbol-date axis mismatch in coverage window: "
            f"raw_only={len(raw_set - enriched_set)}, enriched_only={len(enriched_set - raw_set)}"
        )
    all_dates = (
        pl.scan_parquet(
            [str(path) for path in sorted(KLINE.glob("date=*/part.parquet"))],
            extra_columns="ignore",
        )
        .select("date")
        .filter((pl.col("date") >= pl.lit(COVERAGE_START)) & (pl.col("date") <= pl.lit(COVERAGE_END)))
        .collect()
        .unique()
    )
    sessions = int(all_dates.height)
    if sessions != 725:
        raise RuntimeError(f"coverage session count changed: {sessions} != 725")
    grouped = enriched.group_by("symbol").agg(
        pl.col("date").n_unique().alias("train_rows"),
        pl.col("date").min().alias("first_kline_date"),
        pl.col("date").max().alias("last_kline_date"),
    )
    by_symbol = {str(row["symbol"]): row for row in grouped.iter_rows(named=True)}
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        item = by_symbol.get(symbol)
        count = int(item["train_rows"]) if item else 0
        fraction = count / sessions
        selected = fraction >= COVERAGE_THRESHOLD
        if selected:
            reason = None
        elif count == 0:
            reason = "no_kline_rows_in_coverage_window"
        else:
            reason = "train_coverage_below_95pct"
        rows.append(
            {
                "symbol": symbol,
                "name": current["names"][symbol],
                "train_rows": count,
                "train_sessions": sessions,
                "coverage_fraction": round(fraction, 10),
                "first_kline_date": str(item["first_kline_date"]) if item and item["first_kline_date"] else None,
                "last_kline_date": str(item["last_kline_date"]) if item and item["last_kline_date"] else None,
                "selected": bool(selected),
                "exclusion_reason": reason,
            }
        )
    selected = [row for row in rows if row["selected"]]
    excluded = [row for row in rows if not row["selected"]]
    selected_symbols = sorted(str(row["symbol"]) for row in selected)
    if len(selected_symbols) != EXPECTED_FIXED_SYMBOLS:
        raise RuntimeError(f"fixed universe size changed: {len(selected_symbols)} != {EXPECTED_FIXED_SYMBOLS}")
    if len(excluded) != EXPECTED_EXCLUDED:
        raise RuntimeError(f"excluded count changed: {len(excluded)} != {EXPECTED_EXCLUDED}")
    any_kline = sum(1 for row in rows if row["train_rows"] > 0)
    if any_kline != EXPECTED_ANY_KLINE:
        raise RuntimeError(f"any-kline count changed: {any_kline} != {EXPECTED_ANY_KLINE}")
    zero_kline = sorted(str(row["symbol"]) for row in rows if row["train_rows"] == 0)
    if zero_kline != EXPECTED_ZERO_KLINE:
        raise RuntimeError(f"zero-kline symbols changed: {zero_kline} != {EXPECTED_ZERO_KLINE}")
    selected_coverages = [float(row["coverage_fraction"]) for row in selected]
    summary = {
        "current_member_count": len(rows),
        "any_kline_count": any_kline,
        "selected_count": len(selected),
        "excluded_count": len(excluded),
        "sessions": sessions,
        "coverage_threshold": COVERAGE_THRESHOLD,
        "selected_min_coverage": round(min(selected_coverages), 10),
        "selected_median_coverage": round(float(statistics.median(selected_coverages)), 10),
        "selected_mean_coverage": round(float(statistics.mean(selected_coverages)), 10),
        "selected_full_725_count": sum(1 for row in selected if int(row["train_rows"]) == sessions),
        "excluded_zero_kline_count": len(zero_kline),
        "zero_kline_symbols": zero_kline,
    }
    return {
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "current_members": {
            "path": current["path"],
            "sha256": current["sha256"],
            "as_of": current["as_of"],
            "source": current["source"],
            "fetched_at": current["fetched_at"],
            "count": current["count"],
        },
        "coverage_window": {"start": str(COVERAGE_START), "end": str(COVERAGE_END), "sessions": sessions},
        "coverage_threshold": COVERAGE_THRESHOLD,
        "selected_symbols": selected_symbols,
        "selected_symbols_sha256": _text_list_sha256(selected_symbols),
        "coverage_table": rows,
        "coverage_table_sha256": _canonical_sha256(rows),
        "excluded": excluded,
        "exclusion_table_sha256": _canonical_sha256(excluded),
        "summary": summary,
    }


def _fixed_price_panel(root: Path, symbols: list[str]) -> pl.DataFrame:
    r530 = R578._load_module("research_r530_unified_factor_library_mc")
    r547 = R578._load_module("research_r547_incremental_factor_screen")
    paths = sorted((Path(root) / KLINE.relative_to(ROOT)).glob("date=*/part.parquet"))
    prices = (
        pl.scan_parquet([str(path) for path in paths])
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= pl.lit(r547.LOAD_START))
            & (pl.col("date") <= pl.lit(END))
        )
        .select(
            [
                "symbol",
                "date",
                "close",
                "raw_close",
                "open",
                "high",
                "low",
                "volume",
                "amount",
                "turnover_rate",
                "consecutive_limit_ups",
            ]
        )
        .collect()
        .sort(["symbol", "date"])
    ).with_columns(
        pl.coalesce([pl.col("raw_close"), pl.col("close")]).alias("raw_close"),
        (
            pl.col("close").shift(-r547.HORIZON).over("symbol") / pl.col("close") - 1.0
        ).alias("forward_return_5d"),
        pl.when((pl.col("turnover_rate") > 0) & (pl.col("volume") > 0))
        .then((pl.col("close") * pl.col("volume") / pl.col("turnover_rate")).log())
        .otherwise(None)
        .alias("log_float_mv"),
    )
    industry = r530.load_pit_industry(root)
    prices = r530.map_industry_asof(prices, industry)
    return prices.sort(["date", "symbol"])


def build_fixed_score_panel(
    root: Path, fixed_symbols: list[str]
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """Reuse R578.build_score_panel with the membership join parameterized to a fixed pool.

    R578.build_score_panel calls module-global _load_membership/_load_price_panel.
    We temporarily replace those two callables in memory; R578 file bytes are never changed.
    """
    original_membership = R578._load_membership
    original_price = R578._load_price_panel
    try:
        R578._load_membership = lambda _root: pl.DataFrame({"symbol": fixed_symbols})
        R578._load_price_panel = lambda _root, _membership: _fixed_price_panel(_root, fixed_symbols)
        panel, candidate_panel, coverage = R578.build_score_panel(root)
    finally:
        R578._load_membership = original_membership
        R578._load_price_panel = original_price
    if sorted(str(value) for value in candidate_panel["symbol"].unique().to_list()) != fixed_symbols:
        raise RuntimeError("fixed candidate panel symbol set mismatch")
    return panel, candidate_panel, coverage


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    market = prepared.market_data
    labels = [str(value) for value in market.timestamp_labels]
    symbols = [str(value) for value in market.symbols]
    shape = tuple(int(value) for value in market.close.shape)
    if shape != (len(labels), len(symbols)):
        raise RuntimeError(
            f"prepared matrix close shape {shape} != (dates={len(labels)}, symbols={len(symbols)})"
        )
    return {
        "symbols": len(symbols),
        "dates": len(labels),
        "rows": int(shape[0] * shape[1]),
        "start": labels[0] if labels else None,
        "end": labels[-1] if labels else None,
        "close_sha256": array_digest(market.close),
        "symbols_sha256": _text_list_sha256(symbols),
        "dates_sha256": _text_list_sha256(labels),
    }


def _load_fixed_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    universe = build_fixed_universe(root)
    fixed_symbols = list(universe["selected_symbols"])
    panel, candidate_panel, coverage = build_fixed_score_panel(root, fixed_symbols)
    runtime = R542.load_runtime(root)
    runtime_fixed = {**runtime, "symbols": fixed_symbols}
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    for window, (start, end) in WINDOWS.items():
        prepared = R578._prepare(runtime_fixed, service, panel, start, end)
        prepared_by_window[window] = prepared
        preview = _prepared_preview(prepared)
        if preview["symbols"] != len(fixed_symbols):
            raise RuntimeError(
                f"R630 prepared {window} symbols {preview['symbols']} != fixed {len(fixed_symbols)}"
            )
        if preview["dates"] != EXPECTED_PREPARED_DATES[window]:
            raise RuntimeError(
                f"R630 prepared {window} dates {preview['dates']} != expected {EXPECTED_PREPARED_DATES[window]}"
            )
        prepared_matrix[window] = preview
    return {
        "universe": universe,
        "panel": panel,
        "candidate_panel": candidate_panel,
        "coverage": coverage,
        "runtime": runtime,
        "runtime_fixed": runtime_fixed,
        "p5": p5,
        "service": service,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
    }


def _snapshot_binding(root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    full = tree_hash(KLINE)
    through_cutoff = tree_hash(KLINE, None, END)
    windows: dict[str, Any] = {}
    for window, (_, end) in WINDOWS.items():
        load_start = date.fromisoformat(str(prepared_matrix[window]["start"]))
        item = {
            **tree_hash(KLINE, load_start, end),
            "load_start": str(load_start),
            "load_end": str(end),
        }
        windows[window] = item
    pairs = R578.load_confirmed_pairs(root)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = R578.confirmed_pair_hash(pairs)
    v3 = tree_hash(V3_TIMESERIES)
    matrix_generation = _matrix_generation()
    return {
        "kline_daily_enriched_full": full,
        "kline_daily_enriched_through_2026_11_05": through_cutoff,
        "kline_daily_enriched_windows": windows,
        "v3_timeseries": v3,
        "membership_sha256": sha256(MEMBERSHIP),
        "industry_sha256": sha256(INDUSTRY),
        "confirmed_pair_count": len(pairs),
        "confirmed_pairs_sha256": pair_hash,
        "matrix_generation": matrix_generation,
        "current_members": universe["current_members"],
        "coverage_window": universe["coverage_window"],
        "coverage_threshold": universe["coverage_threshold"],
        "selected_count": universe["summary"]["selected_count"],
        "selected_symbols_sha256": universe["selected_symbols_sha256"],
        "coverage_table_sha256": universe["coverage_table_sha256"],
        "exclusion_table_sha256": universe["exclusion_table_sha256"],
        "pit_end": PIT_END,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在固定当前 300 成分中按 train 覆盖 >=95% 得到的 283 只完整池上，"
            "R578 的 conditional_equal（73-pair 宏观门控 score）是否仍跑输/跑赢 static_equal"
            "（13 因子 core_score 等权），R626D/R627A 的 PIT gate 失败有多少来自覆盖缺口？"
        ),
        "hypothesis": (
            "固定池消除了历史 PIT 池中 138/54 只退出成分无价格造成的覆盖缺口，"
            "但因使用当前成分仍有选池前视偏差；若 validation 仍大幅负，策略弱势是真实的；"
            "若 validation 显著改善，则此前失败至少部分来自覆盖缺口/样本构造。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "coverage_window": {"start": str(COVERAGE_START), "end": str(COVERAGE_END)},
        "costs": {window: list(costs) for window, costs in COSTS_BY_WINDOW.items()},
        "variants": {
            "conditional_equal": "R578 majority-gated score（73-pair 宏观条件门控），equal sizing",
            "static_equal": "13 因子 rank percentile 等权均值 core_score，equal sizing",
        },
        "primary_variant": "conditional_equal",
        "control_variant": "static_equal",
        "mirror_primary_variant": "static_equal",
        "mirror_control_variant": "conditional_equal",
        "run_matrix": _run_matrix_document(),
        "expected_run_count": EXPECTED_RUN_COUNT,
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


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant, window, costs in RUN_MATRIX:
        for cost in costs:
            rows.append({"variant": variant, "window": window, "cost": cost})
    if len(rows) != EXPECTED_RUN_COUNT:
        raise RuntimeError("run matrix count mismatch")
    return rows


def _gate_table_specs(control_label: str) -> tuple[dict[str, Any], ...]:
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
        {"check": "stress_3x_excess_annual_min", "prereg_keys": ["stress_3x_excess_annual_min"], "kind": "stress", "threshold": 0.06, "operator": ">="},
        {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
        {"check": f"validation_beats_{control_label}_control", "prereg_keys": [f"validation_beats_{control_label}_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
        {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
    )


def _r630_gate_definitions() -> dict[str, Any]:
    if set(GATE_DEFINITIONS) != {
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
        "stress_3x_excess_annual_min",
        "upside_capture_min_defensive",
        "validation_beats_static_control",
        "validation_excess_noise_floor",
    }:
        raise RuntimeError("R630 gate definition key set changed")
    return dict(GATE_DEFINITIONS)


def _mirror_gate_definitions() -> dict[str, Any]:
    return dict(MIRROR_GATE_DEFINITIONS)


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R630 preregistration already exists: {PREREG}")
    gates = _r630_gate_definitions()
    loaded = _load_fixed_panel_and_prepared(root)
    universe = loaded["universe"]
    prepared = loaded["prepared_matrix"]
    snapshot = _snapshot_binding(root, universe, prepared)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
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
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
            "universe": universe,
            "gate_definitions": gates,
            "mirror_gate_definitions": _mirror_gate_definitions(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": KNOWN_LIMITS,
            "snapshot_binding": snapshot,
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared,
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **runtime_binding,
            },
            "source_artifact_binding": source_binding,
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "primary": "conditional_equal",
                "control": "static_equal",
                "mirror_primary": "static_equal",
                "mirror_control": "conditional_equal",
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
            "coverage": {"start": str(COVERAGE_START), "end": str(COVERAGE_END), "sessions": 725},
            **{
                window: {
                    "start": str(WINDOWS[window][0]),
                    "end": str(WINDOWS[window][1]),
                    "load_start": prepared[window]["start"],
                    "load_end": prepared[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
            "pit_end": PIT_END,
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
            "known_limits": KNOWN_LIMITS,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "universe_policy=fixed_current_constituents and historical_pit_claim=false are fixed before any return run",
            "fixed pool = current_members.json 300 ∩ train 2022-01-05..2024-12-31 coverage >=95% (725 sessions)",
            "selected symbol list, full coverage table, exclusion list and their SHA-256 are frozen in prereg",
            "current_members.json hash, fixed pool symbol hash, v3 tree, industry hash and 73 pair hash are bound",
            "per-window kline tree + full tree + through-2026-11-05 tree are bound",
            "prepared matrix symbols/dates/rows/close_sha256 and symbols/dates SHA-256 are bound before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "two variants × four windows × 2x/3x plus full 5x = 18 runs",
            "R578 original 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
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
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    prereg_hash = verify_sidecar(PREREG)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R630 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R630 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _r630_gate_definitions():
        raise RuntimeError("R630 prereg gate definitions changed")
    if prereg.parameters.get("mirror_gate_definitions") != _mirror_gate_definitions():
        raise RuntimeError("R630 prereg mirror gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R630 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R630 historical PIT claim must be false")
    universe = build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R630 fixed universe changed: {key}")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R630 current_members.json changed")
    if universe["summary"]["selected_count"] != EXPECTED_FIXED_SYMBOLS:
        raise RuntimeError("R630 fixed universe count changed")
    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": tree_hash(KLINE),
        "kline_daily_enriched_through_2026_11_05": tree_hash(KLINE, None, END),
        "v3_timeseries": tree_hash(V3_TIMESERIES),
        "membership_sha256": sha256(MEMBERSHIP),
        "industry_sha256": sha256(INDUSTRY),
        "confirmed_pairs_sha256": R578.confirmed_pair_hash(R578.load_confirmed_pairs(root)),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R630 input changed: {key}")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = tree_hash(KLINE, date.fromisoformat(item["load_start"]), date.fromisoformat(item["load_end"]))
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R630 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R630 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R630 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R630 published source artifact bytes changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "universe": universe,
        "snapshot_binding": snapshot,
        "runtime_code_binding": frozen_runtime,
        "source_artifact_binding": source_binding,
    }
    if with_prepared:
        loaded = _load_fixed_panel_and_prepared(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R630 prepared matrix binding mismatch")
        if loaded["universe"]["selected_symbols_sha256"] != universe["selected_symbols_sha256"]:
            raise RuntimeError("R630 fixed universe mismatch between builds")
        result.update(loaded)
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": _r630_gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_r630_gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "expected_run_count": EXPECTED_RUN_COUNT,
        "run_matrix": _run_matrix_document(),
    }


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed_panel_and_prepared(root)
    universe = loaded["universe"]
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "universe_summary": universe["summary"],
        "selected_symbols_sha256": universe["selected_symbols_sha256"],
        "coverage_table_sha256": universe["coverage_table_sha256"],
        "exclusion_table_sha256": universe["exclusion_table_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_coverage": loaded["coverage"],
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "expected_run_count": EXPECTED_RUN_COUNT,
        "run_matrix": _run_matrix_document(),
    }


def _annualize(total_return: float, observations: int) -> float:
    if observations <= 0 or total_return <= -1.0:
        raise ValueError("cannot annualize return")
    years = observations / 252.0
    return (1.0 + total_return) ** (1.0 / years) - 1.0


def _run_metrics(run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]) -> dict[str, Any]:
    comparison = R554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    excess_annual = _annualize(float(comparison["excess_hs300"]), observations)
    excess_equal_weight = _annualize(float(comparison["excess_equal_weight"]), observations)
    strategy_annual = float(run["stats"].get("annual_return") or 0.0)
    strategy_sharpe = float(run["stats"].get("sharpe") or 0.0)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None
    excess_sharpe = excess_annual / vol_proxy if vol_proxy and vol_proxy > 0 else None
    downside, upside = R578._capture_proxy(comparison)
    return {
        "excess_hs300_annual": round(excess_annual, 8),
        "excess_equal_weight_annual": round(excess_equal_weight, 8),
        "excess_sharpe": round(excess_sharpe, 8) if excess_sharpe is not None else None,
        "downside_capture": round(downside, 8) if downside is not None else None,
        "upside_capture": round(upside, 8) if upside is not None else None,
        "strategy_vol_proxy": round(vol_proxy, 8) if vol_proxy is not None else None,
        "returns_observations": observations,
        "comparison": comparison,
    }


def _fmt_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{float(value):+.4f}"
    return str(value)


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
    primary_variant: str,
    control_variant: str,
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    defensive = evaluate_gate_policy_excess(
        {"id": primary_variant, "relative_metrics": primary_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": primary_variant, "relative_metrics": primary_relative},
        capture_profile="symmetric",
    )
    stress_3x = R554._period_comparison(runs[f"{primary_variant}|full|3x"], hs300, equal_weight)
    stress_excess = _annualize(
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
        for variant in VARIANTS
        for cost in COSTS_BY_WINDOW["full"]
        for row in [runs[f"{variant}|full|{cost}"]]
    )
    control_label = "static" if control_variant == "static_equal" else "conditional"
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
        "stress_3x_excess_annual_min": stress_excess >= 0.06,
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        f"validation_beats_{control_label}_control": validation_primary > validation_control,
        "validation_excess_noise_floor": validation_primary >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in _gate_table_specs(control_label):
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
                "gap": (
                    "PASS by " if margin is not None and margin >= 0 else "FAIL by "
                )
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


def _subperiod_comparison(
    conditional_run: dict[str, Any], static_run: dict[str, Any], hs300: dict[str, float]
) -> dict[str, Any]:
    conditional_returns = R554._curve_returns(conditional_run["curve"])
    static_returns = R554._curve_returns(static_run["curve"])
    rows: list[dict[str, Any]] = []
    for label, start, end in SUBPERIODS:
        conditional_value = R554._period_return(conditional_returns, start, end)
        static_value = R554._period_return(static_returns, start, end)
        hs300_value = R554._period_return(hs300, start, end)
        rows.append(
            {
                "period": label,
                "start": str(start),
                "end": str(end),
                "conditional_return": round(conditional_value, 8),
                "static_return": round(static_value, 8),
                "hs300_return": round(hs300_value, 8),
                "conditional_excess_hs300": round(conditional_value - hs300_value, 8),
                "static_excess_hs300": round(static_value - hs300_value, 8),
                "conditional_minus_static": round(conditional_value - static_value, 8),
            }
        )
    spreads = [row["conditional_minus_static"] for row in rows]
    positive = [value for value in spreads if value > 0]
    best = max(rows, key=lambda row: row["conditional_minus_static"])
    worst = min(rows, key=lambda row: row["conditional_minus_static"])
    return {
        "baseline_cost": "2x",
        "rows": rows,
        "summary": {
            "period_count": len(rows),
            "periods_conditional_beats_static": len(positive),
            "periods_static_beats_conditional": len([value for value in spreads if value < 0]),
            "best_period": best["period"],
            "best_spread": best["conditional_minus_static"],
            "worst_period": worst["period"],
            "worst_spread": worst["conditional_minus_static"],
            "sum_conditional_minus_static": round(sum(spreads), 8),
            "max_positive_share": (
                round(max(positive) / sum(positive), 8) if positive else None
            ),
        },
    }


def _pit_2x(payload: dict[str, Any], variant: str, window: str) -> dict[str, Any] | None:
    variants = payload.get("metrics", {}).get("variants", {})
    if variant not in variants or window not in variants[variant]:
        return None
    row = variants[variant][window]
    if isinstance(row, dict) and "2x" in row:
        return row["2x"]
    return row if isinstance(row, dict) else None


def _pit_comparison(variants: dict[str, Any]) -> dict[str, Any]:
    r626d = json.loads(R626D_RESULT.read_text(encoding="utf-8"))
    r627a = json.loads(R627A_RESULT.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for window in ("full", "train", "validation", "recent"):
        for variant in VARIANTS:
            pit626 = _pit_2x(r626d, variant, window)
            pit627 = _pit_2x(r627a, variant, window)
            fixed = variants[variant][window]["2x"]
            fixed_metrics = fixed["metrics"]
            pit627_metrics = pit627["metrics"] if pit627 else {}
            pit626_metrics = pit626["metrics"] if pit626 else {}
            rows.append(
                {
                    "window": window,
                    "variant": variant,
                    "r626d_pit_excess_annual": pit626_metrics.get("excess_hs300_annual"),
                    "r627a_pit_excess_annual": pit627_metrics.get("excess_hs300_annual"),
                    "r630_fixed_excess_annual": fixed_metrics.get("excess_hs300_annual"),
                    "delta_vs_r627a": (
                        round(fixed_metrics["excess_hs300_annual"] - pit627_metrics["excess_hs300_annual"], 8)
                        if pit627_metrics.get("excess_hs300_annual") is not None
                        else None
                    ),
                    "delta_vs_r626d": (
                        round(fixed_metrics["excess_hs300_annual"] - pit626_metrics["excess_hs300_annual"], 8)
                        if pit626_metrics.get("excess_hs300_annual") is not None
                        else None
                    ),
                    "r626d_pit_excess_sharpe": pit626_metrics.get("excess_sharpe"),
                    "r627a_pit_excess_sharpe": pit627_metrics.get("excess_sharpe"),
                    "r630_fixed_excess_sharpe": fixed_metrics.get("excess_sharpe"),
                    "r626d_matches_r627a": (
                        pit626_metrics.get("excess_hs300_annual") == pit627_metrics.get("excess_hs300_annual")
                        if pit626 is not None and pit627 is not None
                        else None
                    ),
                }
            )
    summary: dict[str, Any] = {}
    for variant in VARIANTS:
        item: dict[str, Any] = {}
        for window in ("full", "train", "validation", "recent"):
            row = next(row for row in rows if row["variant"] == variant and row["window"] == window)
            item[window] = {
                "delta_vs_r627a": row["delta_vs_r627a"],
                "delta_vs_r626d": row["delta_vs_r626d"],
                "r627a_pit_excess_annual": row["r627a_pit_excess_annual"],
                "r630_fixed_excess_annual": row["r630_fixed_excess_annual"],
            }
        validation_delta = item["validation"]["delta_vs_r627a"]
        if validation_delta is not None:
            if validation_delta > 0.05:
                verdict = "validation 显著改善：此前 PIT gate 失败可能部分来自覆盖缺口/样本构造"
            elif validation_delta >= -0.02:
                verdict = "validation 变化有限：覆盖缺口不是主要解释"
            else:
                verdict = "validation 反而恶化：策略弱势更稳固，覆盖缺口不能解释 PIT 失败"
        else:
            verdict = "validation 对照不可计算"
        item["interpretation"] = verdict
        summary[variant] = item
    return {
        "baseline_cost": "2x",
        "source": {
            "r626d_result_sha256": sha256(R626D_RESULT),
            "r627a_result_sha256": sha256(R627A_RESULT),
        },
        "rows": rows,
        "summary": summary,
        "note": "R626D 无 train run；R627A 覆盖 train 且与 R626D 在共同窗口的 2x 指标逐字段一致。",
    }


def _variant_comparison(conditional_relative: dict[str, Any], static_relative: dict[str, Any]) -> dict[str, Any]:
    full_cond = float(conditional_relative["excess_hs300_annual"])
    full_static = float(static_relative["excess_hs300_annual"])
    recent_cond = float(conditional_relative["excess_hs300_recent"])
    recent_static = float(static_relative["excess_hs300_recent"])
    validation_cond = float(conditional_relative["validation_excess_hs300_annual"])
    validation_static = float(static_relative["validation_excess_hs300_annual"])
    wins = {
        "full": "conditional_equal" if full_cond > full_static else "static_equal",
        "recent": "conditional_equal" if recent_cond > recent_static else "static_equal",
        "validation": "conditional_equal" if validation_cond > validation_static else "static_equal",
    }
    if len(set(wins.values())) == 1:
        overall = f"{next(iter(wins.values()))} wins all three windows"
    else:
        overall = "mixed: " + ", ".join(f"{window}={variant}" for window, variant in wins.items())
    return {
        "full": {
            "conditional_excess_annual": conditional_relative.get("excess_hs300_annual"),
            "static_excess_annual": static_relative.get("excess_hs300_annual"),
            "spread_conditional_minus_static": round(full_cond - full_static, 8),
        },
        "recent": {
            "conditional_excess_annual": conditional_relative.get("excess_hs300_recent"),
            "static_excess_annual": static_relative.get("excess_hs300_recent"),
            "spread_conditional_minus_static": round(recent_cond - recent_static, 8),
        },
        "validation": {
            "conditional_excess_annual": conditional_relative.get("validation_excess_hs300_annual"),
            "static_excess_annual": static_relative.get("validation_excess_hs300_annual"),
            "spread_conditional_minus_static": round(validation_cond - validation_static, 8),
        },
        "excess_sharpe": {
            "conditional": conditional_relative.get("excess_sharpe"),
            "static": static_relative.get("excess_sharpe"),
        },
        "capture": {
            "conditional_downside": conditional_relative.get("downside_capture"),
            "conditional_upside": conditional_relative.get("upside_capture"),
            "static_downside": static_relative.get("downside_capture"),
            "static_upside": static_relative.get("upside_capture"),
        },
        "window_wins": wins,
        "overall": overall,
    }


def _window_comparison_rows(variants: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant in VARIANTS:
        for window in ("full", "train", "validation", "recent"):
            for cost in COSTS_BY_WINDOW[window]:
                row = variants[variant][window][cost]
                metrics = row["metrics"]
                stats = row["stats"]
                rows.append(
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
    if len(rows) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"window comparison rows {len(rows)} != {EXPECTED_RUN_COUNT}")
    return rows


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    runs: dict[str, dict[str, Any]] = {}
    for variant, window, costs in RUN_MATRIX:
        score_field = "score" if variant == "conditional_equal" else "core_score"
        start, end = WINDOWS[window]
        for cost in costs:
            label = f"r630_{variant}_{window}_{cost}"
            print(f"R630: running {variant} {window} {cost}", flush=True)
            run = R578._run_window(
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
            manifest_path = DATA / run["formal_evidence"]["manifest_path"]
            manifest_sha = sha256(manifest_path)
            if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
                raise RuntimeError(f"R630 manifest hash changed: {manifest_path}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_runtime = manifest.get("runtime") or {}
            frozen_runtime = binding["runtime_code_binding"]
            if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
                raise RuntimeError(f"R630 run code bundle mismatch: {manifest_path}")
            if manifest_runtime.get("code_files") != frozen_runtime["files"]:
                raise RuntimeError(f"R630 run code files mismatch: {manifest_path}")
            run["manifest_path"] = run["formal_evidence"]["manifest_path"]
            run["manifest_sha256"] = manifest_sha
            run["run_id"] = run["formal_evidence"]["run_id"]
            run["metrics"] = _run_metrics(run, hs300, equal_weight)
            runs[f"{variant}|{window}|{cost}"] = run

    if len(runs) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R630 run count {len(runs)} != {EXPECTED_RUN_COUNT}")

    def variant_public(variant: str) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for window in ("full", "train", "validation", "recent"):
            items: dict[str, Any] = {}
            for cost in COSTS_BY_WINDOW[window]:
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

    conditional_full = {cost: runs[f"conditional_equal|full|{cost}"] for cost in COSTS_BY_WINDOW["full"]}
    conditional_recent = {cost: runs[f"conditional_equal|recent|{cost}"] for cost in COSTS_BY_WINDOW["recent"]}
    conditional_validation = runs["conditional_equal|validation|2x"]
    static_full = {cost: runs[f"static_equal|full|{cost}"] for cost in COSTS_BY_WINDOW["full"]}
    static_recent = {cost: runs[f"static_equal|recent|{cost}"] for cost in COSTS_BY_WINDOW["recent"]}
    static_validation = runs["static_equal|validation|2x"]

    conditional_relative = R578._relative_metrics(
        conditional_full["2x"], conditional_recent["2x"], conditional_validation, hs300, equal_weight
    )
    static_relative = R578._relative_metrics(
        static_full["2x"], static_recent["2x"], static_validation, hs300, equal_weight
    )
    primary_gate = _evaluate_gate(
        runs,
        "conditional_equal",
        "static_equal",
        conditional_relative,
        static_relative,
        hs300,
        equal_weight,
    )
    mirror_gate = _evaluate_gate(
        runs,
        "static_equal",
        "conditional_equal",
        static_relative,
        conditional_relative,
        hs300,
        equal_weight,
    )
    conclusion = "diagnostic_only" if primary_gate["pass"] else "rejected"
    research_gate_conclusion = (
        "admitted_on_fixed_current_universe"
        if primary_gate["pass"]
        else "rejected_on_fixed_current_universe"
    )
    mirror_research_gate_conclusion = (
        "static_equal_admitted_on_fixed_current_universe"
        if mirror_gate["pass"]
        else "static_equal_rejected_on_fixed_current_universe"
    )
    variants = {
        "conditional_equal": variant_public("conditional_equal"),
        "static_equal": variant_public("static_equal"),
    }
    receipt = build_standard_validation_receipt(
        STANDARD_VALIDATION_DECLARATION["gbm"],
        STANDARD_VALIDATION_DECLARATION["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R630 standard validation failed: {checked['errors']}")

    window_rows = _window_comparison_rows(variants)
    subperiod = _subperiod_comparison(
        conditional_full["2x"], static_full["2x"], hs300
    )
    pit = _pit_comparison(variants)
    variant_comparison = _variant_comparison(conditional_relative, static_relative)
    negative: list[str] = [
        f"primary conditional_equal {row['gate']}: {row['display']}; threshold {row['threshold']}; {row['gap']}"
        for row in primary_gate["failed_details"]
    ]
    negative.extend(
        f"mirror static_equal {row['gate']}: {row['display']}; threshold {row['threshold']}; {row['gap']}"
        for row in mirror_gate["failed_details"]
    )
    if not negative:
        negative = ["none: both conditional_equal primary and static_equal mirror passed all 14 admission checks"]

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": universe,
        "coverage": coverage,
        "variants": variants,
        "relative_metrics": conditional_relative,
        "control_relative_metrics": static_relative,
        "mirror_relative_metrics": static_relative,
        "gate": primary_gate,
        "mirror_gate": mirror_gate,
        "failed_gates": primary_gate["failed_details"],
        "mirror_failed_gates": mirror_gate["failed_details"],
        "research_gate_conclusion": research_gate_conclusion,
        "mirror_research_gate_conclusion": mirror_research_gate_conclusion,
        "window_comparison": window_rows,
        "subperiod_comparison": subperiod,
        "pit_comparison": pit,
        "variant_comparison": variant_comparison,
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
            for variant in VARIANTS
            for window in ("full", "train", "validation", "recent")
            for cost in COSTS_BY_WINDOW[window]
        ],
        "max_avg_exposure_all_full_runs": primary_gate["max_avg_exposure_all_full_runs"],
    }
    gate_results: dict[str, Any] = {
        "primary_variant": "conditional_equal",
        "control_variant": "static_equal",
        "checks": primary_gate["checks"],
        "failed": primary_gate["failed"],
        "pass": primary_gate["pass"],
        "failed_gates": primary_gate["failed_details"],
        "gate_table": primary_gate["table"],
        "primary_defensive_gate": primary_gate["primary_defensive_gate"],
        "primary_symmetric_gate": primary_gate["primary_symmetric_gate"],
        "stress_3x_excess_annual": primary_gate["stress_3x_excess_annual"],
        "max_avg_exposure_all_full_runs": primary_gate["max_avg_exposure_all_full_runs"],
        "mirror": {
            "primary_variant": "static_equal",
            "control_variant": "conditional_equal",
            "checks": mirror_gate["checks"],
            "failed": mirror_gate["failed"],
            "pass": mirror_gate["pass"],
            "failed_gates": mirror_gate["failed_details"],
            "gate_table": mirror_gate["table"],
            "primary_defensive_gate": mirror_gate["primary_defensive_gate"],
            "primary_symmetric_gate": mirror_gate["primary_symmetric_gate"],
            "stress_3x_excess_annual": mirror_gate["stress_3x_excess_annual"],
            "max_avg_exposure_all_full_runs": mirror_gate["max_avg_exposure_all_full_runs"],
            "research_gate_conclusion": mirror_research_gate_conclusion,
        },
        "research_gate_conclusion": research_gate_conclusion,
        "mirror_research_gate_conclusion": mirror_research_gate_conclusion,
        "gate_definitions": _r630_gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_r630_gate_definitions()),
    }
    payload_for_md = {
        "research_id": RESEARCH_ID,
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "mirror_research_gate_conclusion": mirror_research_gate_conclusion,
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": KNOWN_LIMITS,
        "generated_at": generated_at,
    }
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
                sha256(R578_RESULT),
                sha256(R626D_RESULT),
                sha256(R627A_RESULT),
                sha256(R629C_RESULT),
            ],
            "formal_evidence": None,
            "known_limits": KNOWN_LIMITS,
            "negative_knowledge": negative,
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=_render_markdown(payload_for_md),
        operation="r630_fixed_current_universe_evaluation_published",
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


def _fmt_num(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.4f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gate = payload["gate_results"]
    universe = metrics["universe"]
    summary = universe["summary"]
    lines = [
        "# R630 — 固定当前成分池下的因子与组合重新评估",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；research_gate_conclusion=`{payload['research_gate_conclusion']}`；mirror=`{payload['mirror_research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 固定池：当前 {summary['current_member_count']} 只 → 有 kline 行 {summary['any_kline_count']} 只 → 覆盖 ≥95% 入选 {summary['selected_count']} 只；剔除 {summary['excluded_count']} 只。",
        f"- `conditional_equal` primary：14 条 gate {sum(1 for value in gate['checks'].values() if value)} 通过 / {sum(1 for value in gate['checks'].values() if not value)} 失败；失败条目：{', '.join('`' + name + '`' for name in gate['failed']) if gate['failed'] else '无'}。",
        f"- `static_equal` mirror：14 条 gate {sum(1 for value in gate['mirror']['checks'].values() if value)} 通过 / {sum(1 for value in gate['mirror']['checks'].values() if not value)} 失败；失败条目：{', '.join('`' + name + '`' for name in gate['mirror']['failed']) if gate['mirror']['failed'] else '无'}。",
        f"- primary 全样本 2x 年化超额：{_fmt_percent(metrics['relative_metrics']['excess_hs300_annual'])}；近期：{_fmt_percent(metrics['relative_metrics']['excess_hs300_recent'])}；验证期：{_fmt_percent(metrics['relative_metrics']['validation_excess_hs300_annual'])}。",
        f"- control static 全样本 2x 年化超额：{_fmt_percent(metrics['control_relative_metrics']['excess_hs300_annual'])}；近期：{_fmt_percent(metrics['control_relative_metrics']['excess_hs300_recent'])}；验证期：{_fmt_percent(metrics['control_relative_metrics']['validation_excess_hs300_annual'])}。",
        f"- 固定池上谁更优：{metrics['variant_comparison']['overall']}。",
        "",
        "## 固定池构建与覆盖",
        "",
        f"- `current_members.json`：`{universe['current_members']['path']}`，as_of `{universe['current_members']['as_of']}`，source `{universe['current_members']['source']}`，fetch `{universe['current_members']['fetched_at']}`，count {universe['current_members']['count']}。",
        f"- coverage window `{universe['coverage_window']['start']}..{universe['coverage_window']['end']}`，{universe['coverage_window']['sessions']} sessions；阈值 ≥{universe['coverage_threshold']:.0%}。",
        f"- 入选 {summary['selected_count']} 只；selected_min_coverage={summary['selected_min_coverage']:.2%}，median={summary['selected_median_coverage']:.2%}，mean={summary['selected_mean_coverage']:.2%}，full-725={summary['selected_full_725_count']}。",
        f"- 固定池 symbol list SHA-256：`{universe['selected_symbols_sha256']}`；coverage table SHA-256：`{universe['coverage_table_sha256']}`；excluded table SHA-256：`{universe['exclusion_table_sha256']}`。",
        f"- 零覆盖 3 只：{', '.join(summary['zero_kline_symbols'])}。",
        "",
        "### 剔除名单与原因",
        "",
        "| symbol | name | train_rows | coverage | first_kline_date | last_kline_date | reason |",
        "| --- | --- | ---: | ---: | --- | --- | --- |",
    ]
    for row in universe["excluded"]:
        lines.append(
            f"| {row['symbol']} | {row['name']} | {row['train_rows']} | {_fmt_percent(row['coverage_fraction'])} | {row['first_kline_date'] or 'null'} | {row['last_kline_date'] or 'null'} | {row['exclusion_reason']} |"
        )
    lines += [
        "",
        "## 设计与执行",
        "",
        "- primary：`conditional_equal`（R578 73-pair 宏观门控 score）；control：`static_equal`（13 因子 rank percentile 等权均值 core_score）。",
        "- mirror：`static_equal` 作为 primary，`conditional_equal` 作为 control；阈值完全相同，仅角色互换。",
        "- 执行：max_positions=10，industry_cap=3，max_hold_days=60，stop_loss=-0.12，trailing_stop=None，equal sizing，entry/exit=70/40，top_rank=20，open_t+1，无杠杆，最大敞口 100%。",
        "- run 矩阵：两 variant × full/train/validation/recent × 2x/3x（16 run）+ full 5x 两 variant（2 run）= 18 run。",
        f"- windows：full {WINDOWS['full'][0]}..{WINDOWS['full'][1]}；train {WINDOWS['train'][0]}..{WINDOWS['train'][1]}；validation {WINDOWS['validation'][0]}..{WINDOWS['validation'][1]}；recent {WINDOWS['recent'][0]}..{WINDOWS['recent'][1]}。",
        "",
        "## 14 条 admission gate 双向判定",
        "",
        "| # | check（primary 语义） | conditional primary | static mirror |",
        "| ---: | --- | --- | --- |",
    ]
    primary_table = gate["gate_table"]
    mirror_table = gate["mirror"]["gate_table"]
    for index, (prow, mrow) in enumerate(zip(primary_table, mirror_table, strict=True), start=1):
        pmark = "PASS" if prow["pass"] else "FAIL"
        mmark = "PASS" if mrow["pass"] else "FAIL"
        lines.append(
            f"| {index} | `{prow['check']}` | {pmark}：{prow['display']} ({prow['gap']}) | {mmark}：{mrow['display']} ({mrow['gap']}) |"
        )
    lines += [
        "",
        "## 两 variant 各窗口各成本表现（2x/3x 全部；full 含 5x）",
        "",
    ]
    for variant in VARIANTS:
        lines += [
            f"### {variant}",
            "",
            "| window | cost | annual_return | sharpe | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | max_drawdown | trades | avg_exposure |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for row in metrics["window_comparison"]:
            if row["variant"] != variant:
                continue
            lines.append(
                "| {window} | {cost} | {annual} | {sharpe} | {excess} | {excess_sharpe} | {down} | {up} | {mdd} | {trades} | {exposure} |".format(
                    window=row["window"],
                    cost=row["cost"],
                    annual=_fmt_percent(row["annual_return"]),
                    sharpe=_fmt_num(row["sharpe"]),
                    excess=_fmt_percent(row["excess_hs300_annual"]),
                    excess_sharpe=_fmt_num(row["excess_sharpe"]),
                    down=_fmt_num(row["downside_capture"]),
                    up=_fmt_num(row["upside_capture"]),
                    mdd=_fmt_percent(row["max_drawdown"]),
                    trades=row["trade_count"],
                    exposure=_fmt_num(row["avg_exposure"]),
                )
            )
        lines.append("")
    lines += [
        "## 与 R626D/R627A（PIT 池）逐窗口 excess 对照（2x）",
        "",
        "| window | variant | R626D PIT excess | R627A PIT excess | R630 fixed excess | Δ vs R627A | R626D≡R627A | PIT excess Sharpe | fixed excess Sharpe |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for row in metrics["pit_comparison"]["rows"]:
        lines.append(
            "| {window} | {variant} | {r626} | {r627} | {fixed} | {delta} | {match} | {pitsh} | {fixsh} |".format(
                window=row["window"],
                variant=row["variant"],
                r626=_fmt_percent(row["r626d_pit_excess_annual"]),
                r627=_fmt_percent(row["r627a_pit_excess_annual"]),
                fixed=_fmt_percent(row["r630_fixed_excess_annual"]),
                delta=_fmt_percent(row["delta_vs_r627a"]),
                match={True: "yes", False: "no", None: "—"}[row["r626d_matches_r627a"]],
                pitsh=_fmt_num(row["r627a_pit_excess_sharpe"]),
                fixsh=_fmt_num(row["r630_fixed_excess_sharpe"]),
            )
        )
    lines += [
        "",
        "解读（自动阈值规则）：",
        "",
    ]
    for variant in VARIANTS:
        lines.append(f"- {variant}：{metrics['pit_comparison']['summary'][variant]['interpretation']}。")
    lines += [
        "",
        "## 固定池上 conditional vs static",
        "",
        "| 指标 | conditional_equal | static_equal |",
        "| --- | ---: | ---: |",
        f"| full 2x 年化超额 | {_fmt_percent(metrics['variant_comparison']['full']['conditional_excess_annual'])} | {_fmt_percent(metrics['variant_comparison']['full']['static_excess_annual'])} |",
        f"| recent 2x 年化超额 | {_fmt_percent(metrics['variant_comparison']['recent']['conditional_excess_annual'])} | {_fmt_percent(metrics['variant_comparison']['recent']['static_excess_annual'])} |",
        f"| validation 2x 年化超额 | {_fmt_percent(metrics['variant_comparison']['validation']['conditional_excess_annual'])} | {_fmt_percent(metrics['variant_comparison']['validation']['static_excess_annual'])} |",
        f"| full excess Sharpe | {_fmt_num(metrics['variant_comparison']['excess_sharpe']['conditional'])} | {_fmt_num(metrics['variant_comparison']['excess_sharpe']['static'])} |",
        f"| downside capture | {_fmt_num(metrics['variant_comparison']['capture']['conditional_downside'])} | {_fmt_num(metrics['variant_comparison']['capture']['static_downside'])} |",
        f"| upside capture | {_fmt_num(metrics['variant_comparison']['capture']['conditional_upside'])} | {_fmt_num(metrics['variant_comparison']['capture']['static_upside'])} |",
        "",
        "## 子时段（2x）",
        "",
        "| period | conditional | static | hs300 | conditional excess | static excess | conditional - static |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["subperiod_comparison"]["rows"]:
        lines.append(
            f"| {row['period']} | {_fmt_percent(row['conditional_return'])} | {_fmt_percent(row['static_return'])} | {_fmt_percent(row['hs300_return'])} | {_fmt_percent(row['conditional_excess_hs300'])} | {_fmt_percent(row['static_excess_hs300'])} | {_fmt_percent(row['conditional_minus_static'])} |"
        )
    sub = metrics["subperiod_comparison"]["summary"]
    lines += [
        "",
        f"- conditional 在 {sub['periods_conditional_beats_static']}/{sub['period_count']} 个子时段跑赢 static；合计 spread {_fmt_percent(sub['sum_conditional_minus_static'])}。",
        "",
        "## 绑定快照与来源",
        "",
        f"- `kline_daily_enriched` 完整树：`{metrics['snapshot_binding']['kline_daily_enriched_full']['sha256']}`（{metrics['snapshot_binding']['kline_daily_enriched_full']['partition_count']} partitions）",
        f"- `kline_daily_enriched` <=2026-11-05 树：`{metrics['snapshot_binding']['kline_daily_enriched_through_2026_11_05']['sha256']}`",
        f"- `v3_timeseries` 树：`{metrics['snapshot_binding']['v3_timeseries']['sha256']}`",
        f"- membership：`{metrics['snapshot_binding']['membership_sha256']}`",
        f"- industry：`{metrics['snapshot_binding']['industry_sha256']}`",
        f"- 73 pair hash：`{metrics['snapshot_binding']['confirmed_pairs_sha256']}`",
        f"- current_members.json：`{metrics['snapshot_binding']['current_members']['sha256']}`",
        f"- fixed pool symbols：`{metrics['snapshot_binding']['selected_symbols_sha256']}`（{metrics['snapshot_binding']['selected_count']} 只）",
        f"- runtime code_sha256：`{metrics['runtime_code_binding']['code_sha256']}`",
        "",
        "### KLINE 逐窗口树",
        "",
        "| 窗口 | load_start | load_end | partitions | tree_sha256 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for window in ("full", "train", "validation", "recent"):
        item = metrics["snapshot_binding"]["kline_daily_enriched_windows"][window]
        lines.append(
            f"| {window} | {item['load_start']} | {item['load_end']} | {item['partition_count']} | `{item['sha256']}` |"
        )
    lines += [
        "",
        "### Prepared matrix 指纹",
        "",
        "| 窗口 | symbols | dates | rows | start | end | close_sha256 |",
        "| --- | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for window in ("full", "train", "validation", "recent"):
        item = metrics["prepared_matrix_binding"][window]
        lines.append(
            f"| {window} | {item['symbols']} | {item['dates']} | {item['rows']} | {item['start']} | {item['end']} | `{item['close_sha256']}` |"
        )
    lines += ["", "### 来源三件套", ""]
    for source in ("r578", "r626d", "r627a", "r629c"):
        item = metrics["source_artifact_binding"][source]
        lines.append(
            f"- {source.upper()}：prereg=`{item['preregistration_sha256']}`，result=`{item['result_sha256']}`，md=`{item['markdown_sha256']}`，runner=`{item['runner_sha256']}`"
        )
    lines += ["", "## 已知限制", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r630_attempt1_failure.json"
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
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R630 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:  # fail closed and retain evidence
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R630 failed; attempt record written to {attempt}", file=sys.stderr)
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
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "mirror_research_gate_conclusion": payload["gate_results"]["mirror_research_gate_conclusion"],
                "failed_gates": payload["gate_results"]["failed_gates"],
                "mirror_failed_gates": payload["gate_results"]["mirror"]["failed_gates"],
                "gate_checks": payload["gate_results"]["checks"],
                "mirror_gate_checks": payload["gate_results"]["mirror"]["checks"],
                "relative_metrics": {
                    key: payload["metrics"]["relative_metrics"][key]
                    for key in (
                        "excess_hs300_annual",
                        "excess_hs300_recent",
                        "validation_excess_hs300_annual",
                        "excess_sharpe",
                        "downside_capture",
                        "upside_capture",
                    )
                },
                "control_relative_metrics": {
                    key: payload["metrics"]["control_relative_metrics"][key]
                    for key in (
                        "excess_hs300_annual",
                        "excess_hs300_recent",
                        "validation_excess_hs300_annual",
                        "excess_sharpe",
                        "downside_capture",
                        "upside_capture",
                    )
                },
                "universe_summary": payload["metrics"]["universe"]["summary"],
                "pit_summary": payload["metrics"]["pit_comparison"]["summary"],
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
