#!/usr/bin/env python3
"""R626: R578 原始 admission gate 的当前快照完整重验。

纯历史 PIT 诊断重验。按 R578 原三步 variant 矩阵
（conditional_equal / static_equal / conditional_vol14）在当前本地快照上重跑，
并用 R578 preregistration 的原始 gate 阈值逐条判定；不新增、不放宽、不替换
任何阈值，不修改任何已发布 R578 字节。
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

RESEARCH_ID = "R626D"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r626d_r578_current_snapshot_revalidation_preregistration.json"
)
RUNNER = "scripts/research_r626d_r578_current_snapshot_revalidation.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.json"
MARKDOWN = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.md"

KLINE = DATA / "kline_daily_enriched"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
MATRIX_GENERATION = DATA / ".matrix_generation_stock.json"

R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R625_PREREG = RESEARCH / "r625_backtest_reproducibility_audit_preregistration.json"
R625_RESULT = RESEARCH / "r625_backtest_reproducibility_audit_result.json"
R625_MARKDOWN = RESEARCH / "r625_backtest_reproducibility_audit_result.md"
R625_RUNNER = ROOT / "scripts" / "research_r625_backtest_reproducibility_audit.py"
R626_PREREG = RESEARCH / "r626_r578_current_snapshot_revalidation_preregistration.json"
R626_RUNNER = ROOT / "scripts" / "research_r626_r578_current_snapshot_revalidation.py"
R626_ATTEMPT = RESEARCH / "r626_attempt1_runtime_failure.json"
R626A_PREREG = RESEARCH / "r626a_r578_current_snapshot_revalidation_preregistration.json"
R626A_RESULT = RESEARCH / "r626a_r578_current_snapshot_revalidation_result.json"
R626A_MARKDOWN = RESEARCH / "r626a_r578_current_snapshot_revalidation_result.md"
R626A_RUNNER = ROOT / "scripts" / "research_r626a_r578_current_snapshot_revalidation.py"
R626B_PREREG = RESEARCH / "r626b_r578_current_snapshot_revalidation_preregistration.json"
R626B_RUNNER = ROOT / "scripts" / "research_r626b_r578_current_snapshot_revalidation.py"
R626B_ATTEMPT = RESEARCH / "r626b_attempt1_failure.json"
R626C_PREREG = RESEARCH / "r626c_r578_current_snapshot_revalidation_preregistration.json"
R626C_RUNNER = ROOT / "scripts" / "research_r626c_r578_current_snapshot_revalidation.py"
R626C_ATTEMPT = RESEARCH / "r626c_attempt1_failure.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
PIT_END = "2026-11-05"
COSTS = ("2x", "3x", "5x")

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}

RUN_MATRIX: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("conditional_equal", "full", COSTS),
    ("conditional_equal", "recent", COSTS),
    ("conditional_equal", "validation", ("2x",)),
    ("static_equal", "full", COSTS),
    ("static_equal", "recent", COSTS),
    ("static_equal", "validation", ("2x",)),
    ("conditional_vol14", "full", ("2x",)),
    ("conditional_vol14", "recent", ("2x",)),
    ("conditional_vol14", "validation", ("2x",)),
)
EXPECTED_RUN_COUNT = sum(len(costs) for _, _, costs in RUN_MATRIX)
assert EXPECTED_RUN_COUNT == 17

# R578 preregistration 原始 gate，逐条照搬（含被禁用为 false 的 5x hard rejection 策略开关）。
EXPECTED_R578_GATES: dict[str, Any] = {
    "downside_capture_max": 1.0,
    "excess_sharpe_min": 0.4,
    "five_x_hard_rejection": False,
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

# R578 发布结果用 14 个 admission check 承载上述字段:
# formal_evidence_required -> formal_evidence_all_passed
# max_exposure_pct + no_leverage -> no_leverage_max_exposure
GATE_TABLE: tuple[dict[str, Any], ...] = (
    {"check": "downside_capture_max", "prereg_keys": ["downside_capture_max"], "kind": "relative", "metric": "downside_capture", "threshold": 1.0, "operator": "<"},
    {"check": "excess_sharpe_min", "prereg_keys": ["excess_sharpe_min"], "kind": "relative", "metric": "excess_sharpe", "threshold": 0.4, "operator": ">="},
    {"check": "formal_evidence_all_passed", "prereg_keys": ["formal_evidence_required"], "kind": "boolean", "threshold": True, "operator": "=="},
    {"check": "full_beats_static_control", "prereg_keys": ["full_beats_static_control"], "kind": "comparator", "window": "full", "threshold": 0.0, "operator": "spread>"},
    {"check": "full_excess_annual_min", "prereg_keys": ["full_excess_annual_min"], "kind": "relative", "metric": "excess_hs300_annual", "threshold": 0.08, "operator": ">="},
    {"check": "no_leverage_max_exposure", "prereg_keys": ["max_exposure_pct", "no_leverage"], "kind": "exposure", "threshold": 1.0, "operator": "<="},
    {"check": "primary_core_excess", "prereg_keys": ["primary_core_excess"], "kind": "boolean", "threshold": True, "operator": "=="},
    {"check": "primary_symmetric_capture_diagnostic", "prereg_keys": ["primary_symmetric_capture_diagnostic"], "kind": "boolean", "threshold": True, "operator": "=="},
    {"check": "recent_beats_static_control", "prereg_keys": ["recent_beats_static_control"], "kind": "comparator", "window": "recent", "threshold": 0.0, "operator": "spread>"},
    {"check": "recent_excess_annual_positive", "prereg_keys": ["recent_excess_annual_positive"], "kind": "relative", "metric": "excess_hs300_recent", "threshold": 0.0, "operator": ">"},
    {"check": "stress_3x_excess_annual_min", "prereg_keys": ["stress_3x_excess_annual_min"], "kind": "stress", "threshold": 0.06, "operator": ">="},
    {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
    {"check": "validation_beats_static_control", "prereg_keys": ["validation_beats_static_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
    {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
)

KNOWN_LIMITS = [
    "R626D 是 R626→R626A→R626B→R626C 之后的绑定完备重验：R626 attempt1 在结果发布前因展示层 KeyError 失败；R626A 已发布为 rejected，但其 prereg 未绑定 prepared matrix 的 rows/close_sha256 与 runtime code per-file sha256；R626B/R626C 冻结完整绑定但分别在 run 前因 full 窗口映射和 prepared full 矩阵缺失失败；R626D 保留前序字节，修复后按同一数据、阈值与 17-run 矩阵重跑。",
    "R626 是当前本地快照（kline_daily_enriched 完整树哈希与逐窗口树哈希均已绑定，PIT end=2026-11-05）上的纯历史诊断重验，不是对 R578 旧价格快照的逐字节复现。",
    "R578 原始 preregistration/result/markdown 字节与其 `admitted_for_research` 状态保持不变；R626 只新增自己的证据，不改写或回滚任何已发布文件。",
    "R626 逐条照搬 R578 preregistration 的原始 admission gate 阈值；不放宽、不新增、不替换阈值，也不因当前结果改变 gate 定义。",
    "当前快照的 HS300 成员与行业历史是当前名单回溯投影的重建代理，存在幸存者偏差；R626 的绝对水平只对当前快照成立。",
    "prepared matrix 已在任何收益回测前绑定每窗口 symbols/dates/rows/start/end/close_sha256；runtime code 已绑定逐文件 sha256 与完整 code bundle。",
    "R626 为 diagnostic_simulation，不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据；output_policy 全为 false/null。",
    "R626 只读本地历史数据；不采集、不同步、不定时、不联网、不生成订单或 active version。",
    "若当前结果未通过 R578 原 gate，说明该 gate 在当前快照上被证伪；不得用参数搜索或阈值调整挽救。",
]

STANDARD_VALIDATION_DECLARATION = {
    "schema_version": 1,
    "suite_version": "v1",
    "gbm": {
        "status": "not_applicable",
        "required": False,
        "reason": "R626 是当前快照纯历史诊断重验，不产生新的策略声明或 GBM 结论。",
    },
    "parameter_mc": {
        "status": "not_applicable",
        "required": False,
        "reason": "无参数搜索；R578 的 73 pair、权重、宏观阈值与 gate 全部冻结。",
    },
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


def array_digest(array: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode())
    digest.update(str(array.shape).encode())
    for start in range(0, len(array), 256):
        block = np.ascontiguousarray(array[start : start + 256])
        digest.update(memoryview(block).cast("B"))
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
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")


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
    return {
        "application": runtime.get("application"),
        "python": runtime.get("python"),
        "polars": runtime.get("polars"),
        "numpy": runtime.get("numpy"),
        "code_sha256": runtime.get("code_sha256"),
        "files": files,
        "required_files": required,
    }


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    market = prepared.market_data
    labels = list(market.timestamp_labels)
    symbols = list(market.symbols)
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
    }


def _load_panel_and_prepared(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    for window, (start, end) in WINDOWS.items():
        prepared = R578._prepare(runtime, service, panel, start, end)
        prepared_by_window[window] = prepared
        prepared_matrix[window] = _prepared_preview(prepared)
    return {
        "panel": panel,
        "candidate_panel": candidate_panel,
        "coverage": coverage,
        "runtime": runtime,
        "p5": p5,
        "service": service,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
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
    return {
        "r578": {
            "preregistration_sha256": sha256(R578_PREREG),
            "result_sha256": sha256(R578_RESULT),
            "markdown_sha256": sha256(R578_MARKDOWN),
            "runner_sha256": sha256(R578_RUNNER),
        },
        "r625": {
            "preregistration_sha256": sha256(R625_PREREG),
            "result_sha256": sha256(R625_RESULT),
            "markdown_sha256": sha256(R625_MARKDOWN),
            "runner_sha256": sha256(R625_RUNNER),
        },
        "r626": {
            "preregistration_sha256": sha256(R626_PREREG),
            "attempt_sha256": sha256(R626_ATTEMPT),
            "runner_sha256": sha256(R626_RUNNER),
        },
        "r626a": {
            "preregistration_sha256": sha256(R626A_PREREG),
            "result_sha256": sha256(R626A_RESULT),
            "markdown_sha256": sha256(R626A_MARKDOWN),
            "runner_sha256": sha256(R626A_RUNNER),
        },
        "r626b": {
            "preregistration_sha256": sha256(R626B_PREREG),
            "attempt_sha256": sha256(R626B_ATTEMPT),
            "runner_sha256": sha256(R626B_RUNNER),
        },
        "r626c": {
            "preregistration_sha256": sha256(R626C_PREREG),
            "attempt_sha256": sha256(R626C_ATTEMPT),
            "runner_sha256": sha256(R626C_RUNNER),
        },
    }


def _expected_source_hashes() -> dict[str, dict[str, str]]:
    return {
        "r578": {
            "preregistration_sha256": "4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e",
            "result_sha256": "d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb",
            "markdown_sha256": "02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a",
            "runner_sha256": "11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3",
        },
        "r625": {
            "preregistration_sha256": "8b113c9f96a549762603c309aaea56f4f529abb4d0e590c6e4a3ef394aa35813",
            "result_sha256": "9615bfdf4628400261aefd288525de7009edf0a52b4fa49a4c69bea28b8c5871",
            "markdown_sha256": "c81f0b0f46ae194246203c03a6ecd02a8234c0ce2bc3e2eca30f66821d9608cc",
            "runner_sha256": "0ef9e883d3d33729323ef73bcd11c076c34b80715ec9f7b4fe8bbe3cef80f600",
        },
        "r626": {
            "preregistration_sha256": "7671fc206d36902d6abd17ce11323dcad577ab6c68d388db335e2055269825fd",
            "attempt_sha256": "c2db22604938e42441d7aff584027b71a13c67b0bf945a094effc7649dfa30ca",
            "runner_sha256": "ca43368b15e75baed4856abe1385eac57e8f28adf812bd286a550e23a99e2b16",
        },
        "r626a": {
            "preregistration_sha256": "25d260324e8c1dea867a39cfc00778662331c785e3fa9cdaedbfbde039f7517f",
            "result_sha256": "7b28dc2957081bdba1ab15a32dbb1f163e576093f3c750ab3c6e8561772f77f6",
            "markdown_sha256": "62b4770e83ca8a6b65c2a8dbfc9dac0b85b8776b6037a7041099fb01c2194813",
            "runner_sha256": "9b1e8917b0695e0c647dc95364cf87f5816426d68d918994f2ec87d1bd193b42",
        },
        "r626b": {
            "preregistration_sha256": "93a8617a6393ff939c870e22ac423368ae12612ef7e4bd91c96f6e5dc49fd6fc",
            "attempt_sha256": "4b343ea052f74690cee073890df0599cbdfc64cd59fd810375c6f7b8f387a465",
            "runner_sha256": "4fa15c3e72fc7a41737552c39edb25e5ebc170b3b470666eedbe8a946e6428a2",
        },
        "r626c": {
            "preregistration_sha256": "ff856e459b76291b13ad3c25138c1832da82344f2ffd0695b34e418973b07124",
            "attempt_sha256": "006db83152bd5ab60509932315b43b4566a5eade60935fad0810faf87e1dede7",
            "runner_sha256": "3418a9c88c6efa4efe8daebc471f86c038535f0c9a052b4002de1c939f38d621",
        },
    }


def _r578_gate_definitions() -> dict[str, Any]:
    payload = json.loads(R578_PREREG.read_text(encoding="utf-8"))
    gates = payload.get("gates")
    if not isinstance(gates, dict):
        raise RuntimeError("R578 preregistration has no gates dict")
    if gates != EXPECTED_R578_GATES:
        raise RuntimeError(
            "R578 gate definitions changed from the expected original 16 fields: "
            f"{sorted(set(gates) ^ set(EXPECTED_R578_GATES)) or 'value mismatch'}"
        )
    return dict(gates)


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant, window, costs in RUN_MATRIX:
        for cost in costs:
            rows.append({"variant": variant, "window": window, "cost": cost})
    if len(rows) != EXPECTED_RUN_COUNT:
        raise RuntimeError("run matrix count mismatch")
    return rows


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "R578 的 14 条原始 admission gate 在当前快照（KLINE 5416f、PIT end 2026-11-05、"
            "当前 prepared matrix 列几何与当前 runtime code）上是否仍能全部通过？"
        ),
        "hypothesis": (
            "R578 的 macro-gated conditional factor composite 的相对优势可能无法在当前快照复现；"
            "R626 以原始阈值逐条重验，不以任何阈值调整挽救结论。"
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "costs": list(COSTS),
        "variants": {
            "conditional_equal": "R578 majority-gated composite, equal sizing (primary)",
            "conditional_vol14": "R578 majority-gated composite, 14% vol target",
            "static_equal": "R578 all-factors equal weight, equal sizing (control)",
        },
        "primary_variant": "conditional_equal",
        "control_variant": "static_equal",
        "run_matrix": _run_matrix_document(),
        "expected_run_count": EXPECTED_RUN_COUNT,
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "max_positions": 10,
            "max_hold_days": 60,
            "industry_cap": 3,
            "stop_loss": -0.12,
        },
        "standard_validation": STANDARD_VALIDATION_DECLARATION,
    }


def _snapshot_binding(prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    full = tree_hash(KLINE)
    if full["sha256"] != "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b":
        raise RuntimeError(f"kline tree changed vs R625 snapshot: {full['sha256']}")
    windows: dict[str, Any] = {}
    for window, (_, end) in WINDOWS.items():
        load_start = date.fromisoformat(str(prepared_matrix[window]["start"]))
        windows[window] = {
            **tree_hash(KLINE, load_start, end),
            "load_start": str(load_start),
            "load_end": str(end),
        }
    pairs = R578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = R578.confirmed_pair_hash(pairs)
    if pair_hash != "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c":
        raise RuntimeError(f"confirmed pair hash changed: {pair_hash}")
    v3 = tree_hash(V3_TIMESERIES)
    if v3["sha256"] != "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f":
        raise RuntimeError(f"v3 extension tree changed: {v3['sha256']}")
    return {
        "kline_daily_enriched_full": full,
        "kline_daily_enriched_windows": windows,
        "v3_timeseries": v3,
        "membership_sha256": sha256(MEMBERSHIP),
        "industry_sha256": sha256(INDUSTRY),
        "confirmed_pair_count": len(pairs),
        "confirmed_pairs_sha256": pair_hash,
        "matrix_generation": _matrix_generation(),
        "pit_end": PIT_END,
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R626 preregistration already exists: {PREREG}")
    for source, expected in _expected_source_hashes().items():
        actual = _source_binding()[source]
        if actual != expected:
            raise RuntimeError(f"{source} published artifact bytes changed: {actual}")
    gates = _r578_gate_definitions()
    loaded = _load_panel_and_prepared(root)
    prepared = loaded["prepared_matrix"]
    snapshot = _snapshot_binding(prepared)
    runtime_binding = _runtime_binding()
    design = scientific_design()
    input_hashes: dict[str, str] = {
        "kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"],
        "v3_timeseries": snapshot["v3_timeseries"]["sha256"],
        "membership": snapshot["membership_sha256"],
        "industry": snapshot["industry_sha256"],
        "confirmed_pairs": snapshot["confirmed_pairs_sha256"],
        "r578_preregistration": sha256(R578_PREREG),
        "r578_result": sha256(R578_RESULT),
        "r578_result_md": sha256(R578_MARKDOWN),
        "r578_runner": sha256(R578_RUNNER),
        "r625_preregistration": sha256(R625_PREREG),
        "r625_result": sha256(R625_RESULT),
        "r625_result_md": sha256(R625_MARKDOWN),
        "r625_runner": sha256(R625_RUNNER),
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        input_hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for file_name in runtime_binding["required_files"]:
        safe = file_name.replace("/", "_").replace(".", "_")
        input_hashes[f"runtime_{safe}"] = runtime_binding["files"][file_name]
    input_hashes.update({
        "r626_preregistration": sha256(R626_PREREG),
        "r626_runner": sha256(R626_RUNNER),
        "r626_attempt": sha256(R626_ATTEMPT),
        "r626a_preregistration": sha256(R626A_PREREG),
        "r626a_result": sha256(R626A_RESULT),
        "r626a_result_md": sha256(R626A_MARKDOWN),
        "r626a_runner": sha256(R626A_RUNNER),
        "r626b_preregistration": sha256(R626B_PREREG),
        "r626b_runner": sha256(R626B_RUNNER),
        "r626b_attempt": sha256(R626B_ATTEMPT),
        "r626c_preregistration": sha256(R626C_PREREG),
        "r626c_runner": sha256(R626C_RUNNER),
        "r626c_attempt": sha256(R626C_ATTEMPT),
    })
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
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "gate_definitions": gates,
            "gate_table_row_count": len(GATE_TABLE),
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
            "source_artifact_binding": _source_binding(),
            "amendment": {
                "predecessor": "R626C",
                "predecessor_attempt": "R626C attempt1 failed before result publication (prepared full window not built)",
                "reason": (
                    "R626A 已发布 rejected，但其 prereg 只绑定单一 KLINE 窗口树，且未绑定每窗口 prepared matrix 的 "
                    "rows/close_sha256 与 runtime code per-file sha256；R626B/R626C 均已冻结完整绑定但在 run 前因 full 窗口"
                    "映射与 prepared full 矩阵缺失缺陷失败；R626D 保留前序字节，修复后按同一设计重跑。"
                ),
                "data_or_gate_changed": False,
                "preserve_predecessor_artifacts": True,
            },
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "all_pass_research_gate_conclusion": "revalidated_on_current_snapshot",
                "any_fail_conclusion": "rejected",
                "any_fail_research_gate_conclusion": "rejected_on_current_snapshot",
                "gate_table_row_count_note": (
                    "R578 发布结果把 formal_evidence_required 记为 formal_evidence_all_passed，"
                    "把 max_exposure_pct 与 no_leverage 合并为 no_leverage_max_exposure；"
                    "因此 16 个 prereg gate 字段由 14 个 admission check 承载。"
                ),
            },
        },
        "sample": {
            "pit_end": PIT_END,
            "full": {"start": str(START), "end": str(END), "load_start": prepared["full"]["start"]},
            "train": {"start": str(START), "end": str(TRAIN_END), "load_start": prepared["train"]["start"]},
            "validation": {"start": str(VALIDATION_START), "end": str(VALIDATION_END), "load_start": prepared["validation"]["start"]},
            "recent": {"start": str(RECENT_START), "end": str(END), "load_start": prepared["recent"]["start"]},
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
            "gate_table_row_count": len(GATE_TABLE),
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "R578 原始 16 个 gate 字段从 R578 preregistration 逐条照搬且未改阈值",
            "R578 发布结果的 14 个 admission check 与 gate 定义的承载关系已固定",
            "R578 原三 variant 矩阵按 7/7/3 共 17 run 执行",
            "prepared matrix 在收益回测前按窗口绑定 symbols/dates/rows/close_sha256",
            "runtime code 在收益回测前绑定至少 engine/strategy/matrix/scoring 五个文件",
            "kline_daily_enriched 完整树与逐窗口 load_start..end 树哈希均绑定",
            "v3 extension tree、membership、industry、73 pair hash 与 R578/R625 三件套 hash 均绑定",
            "纯历史 PIT 到 2026-11-05；无前向采集、同步、定时或网络",
            "R578 原字节与 admitted_for_research 状态不改",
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
        raise RuntimeError("R626 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R626 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _r578_gate_definitions():
        raise RuntimeError("R626 prereg gate definitions do not match R578 originals")
    expected_hashes = {
        "kline_daily_enriched_full": prereg.input_hashes["kline_daily_enriched_full"],
        "v3_timeseries": prereg.input_hashes["v3_timeseries"],
        "membership": prereg.input_hashes["membership"],
        "industry": prereg.input_hashes["industry"],
        "confirmed_pairs": prereg.input_hashes["confirmed_pairs"],
        "r578_preregistration": prereg.input_hashes["r578_preregistration"],
        "r578_result": prereg.input_hashes["r578_result"],
        "r578_result_md": prereg.input_hashes["r578_result_md"],
        "r578_runner": prereg.input_hashes["r578_runner"],
        "r625_preregistration": prereg.input_hashes["r625_preregistration"],
        "r625_result": prereg.input_hashes["r625_result"],
        "r625_result_md": prereg.input_hashes["r625_result_md"],
        "r625_runner": prereg.input_hashes["r625_runner"],
        "r626_preregistration": prereg.input_hashes["r626_preregistration"],
        "r626_runner": prereg.input_hashes["r626_runner"],
        "r626_attempt": prereg.input_hashes["r626_attempt"],
        "r626a_preregistration": prereg.input_hashes["r626a_preregistration"],
        "r626a_result": prereg.input_hashes["r626a_result"],
        "r626a_result_md": prereg.input_hashes["r626a_result_md"],
        "r626a_runner": prereg.input_hashes["r626a_runner"],
        "r626b_preregistration": prereg.input_hashes["r626b_preregistration"],
        "r626b_runner": prereg.input_hashes["r626b_runner"],
        "r626b_attempt": prereg.input_hashes["r626b_attempt"],
        "r626c_preregistration": prereg.input_hashes["r626c_preregistration"],
        "r626c_runner": prereg.input_hashes["r626c_runner"],
        "r626c_attempt": prereg.input_hashes["r626c_attempt"],
    }
    actual = {
        "kline_daily_enriched_full": tree_hash(KLINE)["sha256"],
        "v3_timeseries": tree_hash(V3_TIMESERIES)["sha256"],
        "membership": sha256(MEMBERSHIP),
        "industry": sha256(INDUSTRY),
        "confirmed_pairs": R578.confirmed_pair_hash(R578.load_confirmed_pairs(root)),
        "r578_preregistration": sha256(R578_PREREG),
        "r578_result": sha256(R578_RESULT),
        "r578_result_md": sha256(R578_MARKDOWN),
        "r578_runner": sha256(R578_RUNNER),
        "r625_preregistration": sha256(R625_PREREG),
        "r625_result": sha256(R625_RESULT),
        "r625_result_md": sha256(R625_MARKDOWN),
        "r625_runner": sha256(R625_RUNNER),
        "r626_preregistration": sha256(R626_PREREG),
        "r626_runner": sha256(R626_RUNNER),
        "r626_attempt": sha256(R626_ATTEMPT),
        "r626a_preregistration": sha256(R626A_PREREG),
        "r626a_result": sha256(R626A_RESULT),
        "r626a_result_md": sha256(R626A_MARKDOWN),
        "r626a_runner": sha256(R626A_RUNNER),
        "r626b_preregistration": sha256(R626B_PREREG),
        "r626b_runner": sha256(R626B_RUNNER),
        "r626b_attempt": sha256(R626B_ATTEMPT),
        "r626c_preregistration": sha256(R626C_PREREG),
        "r626c_runner": sha256(R626C_RUNNER),
        "r626c_attempt": sha256(R626C_ATTEMPT),
    }
    for key, expected in expected_hashes.items():
        if actual[key] != expected:
            raise RuntimeError(f"R626 input changed: {key}: {actual[key]} != {expected}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R626 runtime code bundle changed")
    for file_name in runtime_binding["required_files"]:
        if runtime_binding["files"].get(file_name) != frozen_runtime["files"].get(file_name):
            raise RuntimeError(f"R626 runtime code file changed: {file_name}")
    for window, item in prereg.parameters["snapshot_binding"]["kline_daily_enriched_windows"].items():
        if tree_hash(KLINE, date.fromisoformat(item["load_start"]), date.fromisoformat(item["load_end"]))["sha256"] != item["sha256"]:
            raise RuntimeError(f"R626 window kline tree changed: {window}")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": frozen_runtime,
    }
    if with_prepared:
        loaded = _load_panel_and_prepared(root)
        frozen = prereg.parameters["prepared_matrix_binding"]["windows"]
        if loaded["prepared_matrix"] != frozen:
            raise RuntimeError(f"R626 prepared matrix binding mismatch: {loaded['prepared_matrix']} != {frozen}")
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
        "gate_definitions": _r578_gate_definitions(),
        "gate_table_row_count": len(GATE_TABLE),
        "prereg_gate_key_count": len(_r578_gate_definitions()),
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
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


def _old_reference(r578_result: dict[str, Any]) -> dict[str, Any]:
    relative = r578_result["metrics"]["relative_metrics"]
    control = r578_result["metrics"]["control_relative_metrics"]
    gate = r578_result["gate_results"]
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for variant in r578_result["metrics"]["variants"].values()
        for row in variant["full"].values()
    )
    return {
        "relative": relative,
        "control": control,
        "checks": gate["checks"],
        "stress_3x_excess_annual": gate["stress_3x_excess_annual"],
        "primary_defensive_gate": gate["primary_defensive_gate"],
        "primary_symmetric_gate": gate["primary_symmetric_gate"],
        "max_avg_exposure": round(max_avg_exposure, 8),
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


def _gate_comparison(
    old: dict[str, Any],
    current_gate: dict[str, Any],
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    max_avg_exposure: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    failed: list[str] = []
    old_rel = old["relative"]
    old_control = old["control"]
    old_checks = old["checks"]
    new_checks = current_gate["checks"]
    for spec in GATE_TABLE:
        check = str(spec["check"])
        keys = list(spec["prereg_keys"])
        kind = str(spec["kind"])
        if kind == "relative":
            metric = str(spec["metric"])
            old_value = old_rel.get(metric)
            current_value = primary_relative.get(metric)
            threshold = float(spec["threshold"])
            operator = str(spec["operator"])
            if current_value is None:
                margin = None
            elif operator in {">=", ">"}:
                margin = float(current_value) - threshold
            elif operator in {"<=", "<"}:
                margin = threshold - float(current_value)
            else:
                margin = None
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "relative",
                "metric": metric,
                "old_value": old_value,
                "current_value": current_value,
                "threshold": threshold,
                "operator": operator,
                "old_pass": bool(old_checks[check]),
                "new_pass": bool(new_checks[check]),
                "delta_vs_old": round(float(current_value) - float(old_value), 10)
                if isinstance(old_value, (int, float)) and isinstance(current_value, (int, float))
                else None,
                "margin_vs_threshold": round(margin, 10) if margin is not None else None,
                "gap": ("PASS by " if margin is not None and margin >= 0 else "FAIL by " if margin is not None else "UNKNOWN") + (f"{margin:+.4f}" if margin is not None else ""),
            }
            row["old_display"] = _fmt_value(old_value)
            row["current_display"] = _fmt_value(current_value)
        elif kind == "stress":
            old_value = old["stress_3x_excess_annual"]
            current_value = current_gate["stress_3x_excess_annual"]
            threshold = float(spec["threshold"])
            margin = float(current_value) - threshold
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "stress",
                "old_value": old_value,
                "current_value": current_value,
                "threshold": threshold,
                "operator": ">=",
                "old_pass": bool(old_checks[check]),
                "new_pass": bool(new_checks[check]),
                "delta_vs_old": round(float(current_value) - float(old_value), 10),
                "margin_vs_threshold": round(margin, 10),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "old_display": _fmt_value(old_value),
                "current_display": _fmt_value(current_value),
            }
        elif kind == "boolean":
            old_value = bool(old_checks[check])
            current_value = bool(new_checks[check])
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "boolean",
                "old_value": old_value,
                "current_value": current_value,
                "threshold": True,
                "operator": "==",
                "old_pass": old_value,
                "new_pass": current_value,
                "delta_vs_old": None,
                "margin_vs_threshold": None,
                "gap": "PASS" if current_value else "FAIL",
                "old_display": str(old_value).lower(),
                "current_display": str(current_value).lower(),
            }
        elif kind == "comparator":
            window = str(spec["window"])
            old_primary = _window_metric(old_rel, window)
            old_ctrl = _window_metric(old_control, window)
            new_primary = _window_metric(primary_relative, window)
            new_ctrl = _window_metric(control_relative, window)
            old_spread = old_primary - old_ctrl
            new_spread = new_primary - new_ctrl
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "comparator",
                "window": window,
                "old_value": round(old_spread, 10),
                "current_value": round(new_spread, 10),
                "threshold": 0.0,
                "operator": "spread>",
                "old_primary": round(old_primary, 10),
                "old_control": round(old_ctrl, 10),
                "current_primary": round(new_primary, 10),
                "current_control": round(new_ctrl, 10),
                "old_pass": bool(old_checks[check]),
                "new_pass": bool(new_checks[check]),
                "delta_vs_old": round(new_spread - old_spread, 10),
                "margin_vs_threshold": round(new_spread, 10),
                "gap": ("PASS by " if new_spread > 0 else "FAIL by ") + f"{new_spread:+.4f}",
                "old_display": f"{old_primary:+.2%} vs {old_ctrl:+.2%}",
                "current_display": f"{new_primary:+.2%} vs {new_ctrl:+.2%}",
            }
        elif kind == "exposure":
            old_value = float(old["max_avg_exposure"])
            current_value = float(max_avg_exposure)
            threshold = float(spec["threshold"])
            margin = threshold - current_value
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "exposure",
                "old_value": old_value,
                "current_value": current_value,
                "threshold": threshold,
                "operator": "<=",
                "old_pass": bool(old_checks[check]),
                "new_pass": bool(new_checks[check]),
                "delta_vs_old": round(current_value - old_value, 10),
                "margin_vs_threshold": round(margin, 10),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "old_display": f"{old_value:.4f}",
                "current_display": f"{current_value:.4f}",
            }
        else:
            raise RuntimeError(f"unsupported gate row kind: {kind}")
        if not row["new_pass"]:
            failed.append(check)
        rows.append(row)
    return rows, failed


def _prereg_gate_evaluations(
    gates: dict[str, Any],
    rows: list[dict[str, Any]],
    old: dict[str, Any],
    current_gate: dict[str, Any],
) -> dict[str, Any]:
    row_by_check = {row["check"]: row for row in rows}
    evaluations: dict[str, Any] = {}
    for key, threshold in gates.items():
        if key == "five_x_hard_rejection":
            evaluations[key] = {
                "threshold": threshold,
                "old_value": False,
                "current_value": False,
                "old_pass": True,
                "new_pass": True,
                "status": "policy_disabled_not_an_admission_gate",
            }
            continue
        if key == "formal_evidence_required":
            row = row_by_check["formal_evidence_all_passed"]
        elif key in {"max_exposure_pct", "no_leverage"}:
            row = row_by_check["no_leverage_max_exposure"]
        else:
            row = row_by_check.get(key)
        if row is None:
            raise RuntimeError(f"gate key not represented in 14-row table: {key}")
        evaluations[key] = {
            "threshold": threshold,
            "old_value": row["old_value"],
            "current_value": row["current_value"],
            "old_pass": row["old_pass"],
            "new_pass": row["new_pass"],
            "carried_by_check": row["check"],
        }
    return evaluations


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    panel = binding["panel"]
    candidate_panel = binding["candidate_panel"]
    runtime = binding["runtime"]
    p5 = binding["p5"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    runs: dict[str, dict[str, Any]] = {}
    for variant, window, costs in RUN_MATRIX:
        if variant == "conditional_equal":
            score_field, sizing = "score", "equal"
        elif variant == "static_equal":
            score_field, sizing = "core_score", "equal"
        elif variant == "conditional_vol14":
            score_field, sizing = "score", "vol14"
        else:
            raise RuntimeError(f"unknown variant: {variant}")
        start, end = (START, END) if window == "full" else WINDOWS[window]
        for cost in costs:
            label = f"r626_{variant}_{window}_{cost}"
            print(f"R626: running {variant} {window} {cost}", flush=True)
            run = R578._run_window(
                runtime,
                service,
                prepared_by_window[window],
                score_field=score_field,
                sizing=sizing,
                start=start,
                end=end,
                cost_label=cost,
                label=label,
            )
            manifest_path = DATA / run["formal_evidence"]["manifest_path"]
            manifest_sha = sha256(manifest_path)
            if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
                raise RuntimeError(f"R626 manifest hash changed: {manifest_path}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_runtime = manifest.get("runtime") or {}
            frozen_runtime = binding["runtime_code_binding"]
            if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
                raise RuntimeError(f"R626 run code bundle mismatch: {manifest_path}")
            if manifest_runtime.get("code_files") != frozen_runtime["files"]:
                raise RuntimeError(f"R626 run code files mismatch: {manifest_path}")
            run["manifest_path"] = run["formal_evidence"]["manifest_path"]
            run["manifest_sha256"] = manifest_sha
            run["run_id"] = run["formal_evidence"]["run_id"]
            run["metrics"] = _run_metrics(run, hs300, equal_weight)
            runs[f"{variant}|{window}|{cost}"] = run

    if len(runs) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R626 run count {len(runs)} != {EXPECTED_RUN_COUNT}")

    def variant_public(variant: str) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for scope in ("full", "recent"):
            items: dict[str, Any] = {}
            for cost in COSTS:
                row = runs.get(f"{variant}|{scope}|{cost}")
                if row is None:
                    continue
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
            result[scope] = items
        validation = runs[f"{variant}|validation|2x"]
        result["validation"] = {
            "label": validation["label"],
            "start": validation["start"],
            "end": validation["end"],
            "cost": validation["cost"],
            "stats": validation["stats"],
            "trade_count": validation["trade_count"],
            "formal_evidence": validation["formal_evidence"],
            "manifest_sha256": validation["manifest_sha256"],
            "run_id": validation["run_id"],
            "metrics": validation["metrics"],
        }
        return result

    conditional_full = {cost: runs[f"conditional_equal|full|{cost}"] for cost in COSTS}
    conditional_recent = {cost: runs[f"conditional_equal|recent|{cost}"] for cost in COSTS}
    conditional_validation = runs["conditional_equal|validation|2x"]
    static_full = {cost: runs[f"static_equal|full|{cost}"] for cost in COSTS}
    static_recent = {cost: runs[f"static_equal|recent|{cost}"] for cost in COSTS}
    static_validation = runs["static_equal|validation|2x"]
    primary_relative = R578._relative_metrics(
        conditional_full["2x"], conditional_recent["2x"], conditional_validation, hs300, equal_weight
    )
    control_relative = R578._relative_metrics(
        static_full["2x"], static_recent["2x"], static_validation, hs300, equal_weight
    )
    vol14_relative = R578._relative_metrics(
        runs["conditional_vol14|full|2x"],
        runs["conditional_vol14|recent|2x"],
        runs["conditional_vol14|validation|2x"],
        hs300,
        equal_weight,
    )
    current_gate = R578._gate(
        {"relative": primary_relative},
        {"relative": control_relative},
        conditional_full,
        {"2x": conditional_validation},
        {"2x": conditional_recent["2x"]},
        hs300,
        equal_weight,
    )
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for variant in ("conditional_equal", "static_equal", "conditional_vol14")
        for cost in COSTS
        if (row := runs.get(f"{variant}|full|{cost}")) is not None
    )
    old = _old_reference(json.loads(R578_RESULT.read_text(encoding="utf-8")))
    gate_rows, failed_checks = _gate_comparison(old, current_gate, primary_relative, control_relative, max_avg_exposure)
    prereg_gates = _r578_gate_definitions()
    prereg_gate_evaluations = _prereg_gate_evaluations(prereg_gates, gate_rows, old, current_gate)
    failed_prereg_keys = [
        key
        for key, item in prereg_gate_evaluations.items()
        if item.get("status") != "policy_disabled_not_an_admission_gate" and not item.get("new_pass")
    ]
    all_pass = not failed_checks and not failed_prereg_keys
    conclusion = "diagnostic_only" if all_pass else "rejected"
    research_gate_conclusion = "revalidated_on_current_snapshot" if all_pass else "rejected_on_current_snapshot"
    failed_details = [
        {
            "gate": row["check"],
            "prereg_keys": row["prereg_keys"],
            "old_value": row["old_value"],
            "current_value": row["current_value"],
            "threshold": row["threshold"],
            "gap": row["gap"],
        }
        for row in gate_rows
        if not row["new_pass"]
    ]
    receipt = build_standard_validation_receipt(
        STANDARD_VALIDATION_DECLARATION["gbm"],
        STANDARD_VALIDATION_DECLARATION["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R626 standard validation failed: {checked['errors']}")

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics = {
        "design": scientific_design(),
        "coverage": coverage,
        "variants": {
            "conditional_equal": variant_public("conditional_equal"),
            "static_equal": variant_public("static_equal"),
            "conditional_vol14": variant_public("conditional_vol14"),
        },
        "relative_metrics": primary_relative,
        "control_relative_metrics": control_relative,
        "vol14_relative_metrics": vol14_relative,
        "gate": current_gate,
        "gate_comparison": gate_rows,
        "prereg_gate_evaluations": prereg_gate_evaluations,
        "failed_gates": failed_details,
        "failed_prereg_keys": failed_prereg_keys,
        "research_gate_conclusion": research_gate_conclusion,
        "old_reference": {
            "relative_metrics": old["relative"],
            "control_relative_metrics": old["control"],
            "checks": old["checks"],
            "stress_3x_excess_annual": old["stress_3x_excess_annual"],
            "max_avg_exposure": old["max_avg_exposure"],
            "result_sha256": sha256(R578_RESULT),
        },
        "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": _source_binding(),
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
                "code_sha256": binding["runtime_code_binding"]["code_sha256"],
            }
            for variant, window, costs in RUN_MATRIX
            for cost in costs
        ],
        "standard_validation_declaration": STANDARD_VALIDATION_DECLARATION,
    }
    gate_results = {
        "gate_pass": all_pass,
        "checks": current_gate["checks"],
        "failed": failed_checks,
        "failed_gates": failed_details,
        "failed_prereg_keys": failed_prereg_keys,
        "gate_comparison": gate_rows,
        "prereg_gate_evaluations": prereg_gate_evaluations,
        "research_gate_conclusion": research_gate_conclusion,
        "gate_definitions": prereg_gates,
        "old_reference_checks": old["checks"],
        "old_reference_values": {
            "relative_metrics": old["relative"],
            "control_relative_metrics": old["control"],
            "stress_3x_excess_annual": old["stress_3x_excess_annual"],
            "max_avg_exposure": old["max_avg_exposure"],
        },
        "current_values": {
            "relative_metrics": primary_relative,
            "control_relative_metrics": control_relative,
            "stress_3x_excess_annual": current_gate["stress_3x_excess_annual"],
            "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
        },
        "primary_defensive_gate": current_gate["primary_defensive_gate"],
        "primary_symmetric_gate": current_gate["primary_symmetric_gate"],
        "formal_evidence_summary": {
            "all_run_manifests_saved": all(
                row["formal_evidence"].get("persistence") == "saved"
                and row["formal_evidence"].get("lookahead") == "passed"
                and row["formal_evidence"].get("execution_timing") == "passed"
                for row in runs.values()
            ),
            "gate_runs_checked": [
                "conditional_equal|full|2x",
                "conditional_equal|full|3x",
                "conditional_equal|recent|2x",
                "conditional_equal|validation|2x",
            ],
        },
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
            "source_result_hashes": [sha256(R578_RESULT), sha256(R625_RESULT)],
            "formal_evidence": None,
            "known_limits": KNOWN_LIMITS,
            "negative_knowledge": failed_checks or ["none: all 14 admission checks passed"],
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
        markdown=_render_markdown(
            {
                "conclusion": conclusion,
                "research_gate_conclusion": research_gate_conclusion,
                "metrics": metrics,
                "gate_results": gate_results,
                "known_limits": KNOWN_LIMITS,
                "generated_at": generated_at,
            }
        ),
        operation="r626_r578_current_snapshot_revalidation_published",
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
    lines = [
        "# R626 — R578 原始 admission gate 当前快照重验",
        "",
        "> 研究类型：`diagnostic_simulation`。纯历史 PIT，PIT end=`2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；research_gate_conclusion=`{payload['research_gate_conclusion']}`。",
        "> R578 原 result：`admitted_for_research`（原始字节不改）；R626 不继承其状态，只按原始阈值重验。",
        "",
        "## 绑定快照",
        "",
        f"- `kline_daily_enriched` 完整树：`{metrics['snapshot_binding']['kline_daily_enriched_full']['sha256']}`（{metrics['snapshot_binding']['kline_daily_enriched_full']['partition_count']} partitions）",
        f"- matrix generation：`{metrics['snapshot_binding']['matrix_generation']['generation']}`",
        f"- `v3_timeseries` 树：`{metrics['snapshot_binding']['v3_timeseries']['sha256']}`",
        f"- membership：`{metrics['snapshot_binding']['membership_sha256']}`",
        f"- industry：`{metrics['snapshot_binding']['industry_sha256']}`",
        f"- 73 pair hash：`{metrics['snapshot_binding']['confirmed_pairs_sha256']}`",
        "",
        "### KLINE 逐窗口树哈希（load_start..end）",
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
    lines += [
        "",
        "### Runtime code 绑定",
        "",
        f"- runtime code_sha256（10 文件 bundle）：`{metrics['runtime_code_binding']['code_sha256']}`",
        "",
        "| code file | sha256 |",
        "| --- | --- |",
    ]
    for name in metrics["runtime_code_binding"]["required_files"]:
        lines.append(f"| `{name}` | `{metrics['runtime_code_binding']['files'][name]}` |")
    lines += [
        "",
        "## 三 variant × 窗口 × 成本",
        "",
        "> 每个 run 的 excess/sharpe/capture 均按该 run 自己的 curve/comparison 计算；R578 的 3x/5x comparison 字段复用 2x 的展示缺陷未在此沿用。",
        "",
        "| variant | window | cost | annual_return | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | trades |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in ("conditional_equal", "static_equal", "conditional_vol14"):
        vv = metrics["variants"][variant]
        for window in ("full", "validation", "recent"):
            rows = vv[window]
            if isinstance(rows, dict) and isinstance(next(iter(rows.values()), None), dict) and "stats" not in rows:
                for cost, row in rows.items():
                    m = row["metrics"]
                    lines.append(
                        f"| {variant} | {window} | {cost} | {_fmt_percent(row['stats'].get('annual_return'))} | {_fmt_percent(m['excess_hs300_annual'])} | {_fmt_num(m['excess_sharpe'])} | {_fmt_num(m['downside_capture'])} | {_fmt_num(m['upside_capture'])} | {row['trade_count']} |"
                    )
            else:
                row = rows
                m = row["metrics"]
                lines.append(
                    f"| {variant} | {window} | 2x | {_fmt_percent(row['stats'].get('annual_return'))} | {_fmt_percent(m['excess_hs300_annual'])} | {_fmt_num(m['excess_sharpe'])} | {_fmt_num(m['downside_capture'])} | {_fmt_num(m['upside_capture'])} | {row['trade_count']} |"
                )
    lines += [
        "",
        "## 14 条 admission gate 新旧对照",
        "",
        "| # | gate | 旧发布值 | 当前值 | 阈值 | 旧判定 | 新判定 | 差距 |",
        "| ---: | --- | ---: | ---: | ---: | --- | --- | ---: |",
    ]
    for index, row in enumerate(metrics["gate_comparison"], 1):
        threshold = (
            f"{float(row['threshold']):+.4f}"
            if isinstance(row["threshold"], (int, float)) and not isinstance(row["threshold"], bool)
            else str(row["threshold"]).lower()
        )
        lines.append(
            f"| {index} | {row['check']} | {row['old_display']} | {row['current_display']} | {threshold} | {'PASS' if row['old_pass'] else 'FAIL'} | {'PASS' if row['new_pass'] else 'FAIL'} | {row['gap']} |"
        )
    lines += ["", "## 失败条目与差距", ""]
    if payload["gate_results"]["failed_gates"]:
        for item in payload["gate_results"]["failed_gates"]:
            lines.append(
                f"- `{item['gate']}`: 旧 {item['old_value']} -> 当前 {item['current_value']}；阈值 {item['threshold']}；{item['gap']}。"
            )
    else:
        lines.append("- 无：14 条 admission gate 全部通过。")
    lines += [
        "",
        "## R578 原始 16 个 gate 字段判定",
        "",
        "| prereg gate | threshold | old_pass | new_pass | carried_by |",
        "| --- | ---: | --- | --- | --- |",
    ]
    for key, item in metrics["prereg_gate_evaluations"].items():
        lines.append(
            f"| {key} | {item['threshold']} | {item['old_pass']} | {item['new_pass']} | {item.get('carried_by_check', item.get('status', ''))} |"
        )
    lines += ["", "## R578 / R625 来源绑定", ""]
    for source in ("r578", "r625", "r626", "r626a", "r626b", "r626c"):
        item = metrics["source_artifact_binding"][source]
        fields = []
        for label, key in (
            ("prereg", "preregistration_sha256"),
            ("result", "result_sha256"),
            ("md", "markdown_sha256"),
            ("attempt", "attempt_sha256"),
            ("runner", "runner_sha256"),
        ):
            if item.get(key):
                fields.append(f"{label}=`{item[key]}`")
        lines.append(f"- {source.upper()}：" + "，".join(fields))
    lines += ["", "## 已知限制", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r626d_attempt1_failure.json"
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
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R626 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:  # fail closed and retain evidence
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R626 failed; attempt record written to {attempt}", file=sys.stderr)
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
                "failed_gates": payload["gate_results"]["failed_gates"],
                "gate_checks": payload["gate_results"]["checks"],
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
                    )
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
