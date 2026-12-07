#!/usr/bin/env python3
"""R627: static_equal 作为独立 primary 的完整 gate 评估。

纯历史 PIT 诊断研究：以 R578 的 `core_score`（13 因子 rank percentile 等权均值，
无宏观门控、无 support、无 fallback）为 primary，以 R578 的 `score`（宏观条件门控）
为 control，按 R578 原始 14 条 admission gate 阈值做角色互换重验。

本 runner 只读本地历史数据，不采集、不同步、不定时、不联网，不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import traceback

import numpy as np
from datetime import date, datetime
from pathlib import Path
from typing import Any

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

RESEARCH_ID = "R627A"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r627a_static_equal_primary_evaluation_preregistration.json"
)
RUNNER = "scripts/research_r627a_static_equal_primary_evaluation.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r627a_static_equal_primary_evaluation_result.json"
MARKDOWN = RESEARCH / "r627a_static_equal_primary_evaluation_result.md"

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
R626D_PREREG = RESEARCH / "r626d_r578_current_snapshot_revalidation_preregistration.json"
R626D_RESULT = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.json"
R626D_MARKDOWN = RESEARCH / "r626d_r578_current_snapshot_revalidation_result.md"
R626D_RUNNER = ROOT / "scripts" / "research_r626d_r578_current_snapshot_revalidation.py"
R627_PREREG = RESEARCH / "r627_static_equal_primary_evaluation_preregistration.json"
R627_RUNNER = ROOT / "scripts" / "research_r627_static_equal_primary_evaluation.py"
R627_ATTEMPT = RESEARCH / "r627_attempt1_failure.json"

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

# 任务指定的完整矩阵：两 variant × 四窗口 × 三档成本 = 24 run。
RUN_MATRIX: tuple[tuple[str, str, tuple[str, ...]], ...] = tuple(
    (variant, window, COSTS)
    for variant in ("static_equal", "conditional_equal")
    for window in ("full", "train", "validation", "recent")
)
EXPECTED_RUN_COUNT = sum(len(costs) for _, _, costs in RUN_MATRIX)
assert EXPECTED_RUN_COUNT == 24

SUBPERIODS: tuple[tuple[str, date, date], ...] = (
    ("2022H2", date(2022, 6, 30), date(2022, 12, 31)),
    ("2023", date(2022, 12, 31), date(2023, 12, 31)),
    ("2024", date(2023, 12, 31), date(2024, 12, 31)),
    ("2025", date(2024, 12, 31), date(2025, 12, 31)),
    ("2026YTD", date(2025, 12, 31), END),
)

# R578 原始 gate 的角色互换版本。阈值逐条照搬，只把 control 由 static_equal
# 换成 conditional_equal，并相应重命名三条 beats_*_control。
EXPECTED_R627_GATES: dict[str, Any] = {
    "downside_capture_max": 1.0,
    "excess_sharpe_min": 0.4,
    "formal_evidence_required": True,
    "full_beats_conditional_control": True,
    "full_excess_annual_min": 0.08,
    "max_exposure_pct": 1.0,
    "no_leverage": True,
    "primary_core_excess": True,
    "primary_symmetric_capture_diagnostic": True,
    "recent_beats_conditional_control": True,
    "recent_excess_annual_positive": True,
    "stress_3x_excess_annual_min": 0.06,
    "upside_capture_min_defensive": 0.0,
    "validation_beats_conditional_control": True,
    "validation_excess_noise_floor": -0.02,
}

# 15 个 prereg gate 字段由 14 条 admission check 承载：
# - formal_evidence_required -> formal_evidence_all_passed
# - max_exposure_pct + no_leverage -> no_leverage_max_exposure
GATE_TABLE: tuple[dict[str, Any], ...] = (
    {"check": "downside_capture_max", "prereg_keys": ["downside_capture_max"], "kind": "relative", "metric": "downside_capture", "threshold": 1.0, "operator": "<"},
    {"check": "excess_sharpe_min", "prereg_keys": ["excess_sharpe_min"], "kind": "relative", "metric": "excess_sharpe", "threshold": 0.4, "operator": ">="},
    {"check": "formal_evidence_all_passed", "prereg_keys": ["formal_evidence_required"], "kind": "boolean", "threshold": True, "operator": "=="},
    {"check": "full_beats_conditional_control", "prereg_keys": ["full_beats_conditional_control"], "kind": "comparator", "window": "full", "threshold": 0.0, "operator": "spread>"},
    {"check": "full_excess_annual_min", "prereg_keys": ["full_excess_annual_min"], "kind": "relative", "metric": "excess_hs300_annual", "threshold": 0.08, "operator": ">="},
    {"check": "no_leverage_max_exposure", "prereg_keys": ["max_exposure_pct", "no_leverage"], "kind": "exposure", "threshold": 1.0, "operator": "<="},
    {"check": "primary_core_excess", "prereg_keys": ["primary_core_excess"], "kind": "boolean", "threshold": True, "operator": "=="},
    {"check": "primary_symmetric_capture_diagnostic", "prereg_keys": ["primary_symmetric_capture_diagnostic"], "kind": "boolean", "threshold": True, "operator": "=="},
    {"check": "recent_beats_conditional_control", "prereg_keys": ["recent_beats_conditional_control"], "kind": "comparator", "window": "recent", "threshold": 0.0, "operator": "spread>"},
    {"check": "recent_excess_annual_positive", "prereg_keys": ["recent_excess_annual_positive"], "kind": "relative", "metric": "excess_hs300_recent", "threshold": 0.0, "operator": ">"},
    {"check": "stress_3x_excess_annual_min", "prereg_keys": ["stress_3x_excess_annual_min"], "kind": "stress", "threshold": 0.06, "operator": ">="},
    {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
    {"check": "validation_beats_conditional_control", "prereg_keys": ["validation_beats_conditional_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
    {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
)
assert len(GATE_TABLE) == 14

# R626D 已发布的当前快照绑定值；R627A 冻结时必须与这些值一致。
EXPECTED_KLINE_FULL_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_KLINE_WINDOW_TREES = {
    "full": "b5f7ebaf1eefb5e24bdd636a0aadff6938047654e9ffc75ce99e1efb003a1e98",
    "train": "4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6",
    "validation": "1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b",
    "recent": "ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b",
}
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_MEMBERSHIP = "3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d"
EXPECTED_INDUSTRY = "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f"
EXPECTED_PAIR_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_MATRIX_GENERATION = "aea2b77d48994a9cb96498a4c453bc7a"
EXPECTED_RUNTIME_CODE = "e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec"
EXPECTED_RUNTIME_REQUIRED_FILES = {
    "backtest/engine.py": "3a8d49293d6c95a810bd8b7f090fbf7a879ce77bb30d0ede80a4ef3032b49625",
    "backtest/strategy.py": "2e8920c4c87655053eee0cd4cbf7f1f0290300a55cc7546afd9e38dd7cc34b75",
    "backtest/matrix.py": "ae5a6ff344c8b1471b6db0f112c430e373139f48add6d964de583c2f80543132",
    "strategy/engine.py": "18039cf4b0d38366f7820a7c84982ed1ed9cde0faccc94729c6b838640552fe5",
    "strategy/scoring.py": "d7619d8434d3dca4a7100f9127d9787598098c8030fa6cd7360ded805f0c7d96",
}

EXPECTED_SOURCE_HASHES: dict[str, dict[str, str]] = {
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
    "r626d": {
        "preregistration_sha256": "b489e31677d1b283ffc7767209d86a107de7237db14bc46d54970b5c08b2261f",
        "result_sha256": "57147e8feb76630248791ade0ddc330dc7d480fabaaae2467fa4a53eb10bc4b2",
        "markdown_sha256": "d2ae471ff1a5e17fbdc63c232c39873eb82c66973bd303d96302f42bd6c96eda",
        "runner_sha256": "a5ab35fad77b6bc3ef9af68e3f6690d0d77d74f8d5a64aaac02409984d0b0599",
    },
}

STANDARD_VALIDATION_DECLARATION = {
    "schema_version": 1,
    "suite_version": "v1",
    "gbm": {
        "status": "not_applicable",
        "required": False,
        "reason": "R627A 是纯历史诊断重验，不产生新的策略声明或 GBM 结论。",
    },
    "parameter_mc": {
        "status": "not_applicable",
        "required": False,
        "reason": "无参数搜索；R578 的 73 pair、权重、宏观阈值与 gate 全部冻结。",
    },
}

KNOWN_LIMITS = [
    "R627 attempt1 在结果发布前因 negative_knowledge 字段类型违反 ResearchResultEnvelope 约束而失败（未发布 result/markdown）；R627A 仅修复该发布层字段类型，数据、窗口、gate、run 矩阵与全部阈值不变。",
    "R627A 是 diagnostic_simulation：复用 R578 的纯历史回测链，但不是对 R578 旧价格快照的逐字节复现；不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。",
    "R626D 已公开观察到 static_equal validation 年化超额 -17.36%、excess Sharpe -1.65，远差于 conditional_equal 的 -6.09%；R627A 以此为已知风险，不放宽任何 validation 阈值或窗口。",
    "R578 原始 preregistration/result/markdown 字节与其 admitted_for_research 状态保持不变；R627A 只新增证据。",
    "R627A 逐条照搬 R578 原始 14 条 admission gate 阈值，仅将 control 角色由 static_equal 换成 conditional_equal；不放宽、不新增、不替换阈值。",
    "当前快照的 HS300 成员与行业历史是当前名单回溯投影的重建代理，存在幸存者偏差；R627A 的绝对水平只对当前快照成立。",
    "prepared matrix 已在任何收益回测前绑定每窗口 symbols/dates/rows/close_sha256；runtime code 已绑定五个关键文件逐文件 sha256 与完整 code bundle。",
    "static_equal 与 conditional_equal 共享同一 13 因子 rank percentile 输入，差异仅为宏观门控与 support/fallback；两者差异直接对应门控增量。",
    "R627A 只读本地历史数据；纯历史 PIT 到 2026-11-05，无前向采集、同步、定时或网络，无订单或 active version。",
    "若当前结果未通过 R578 原 gate，说明该 gate 在当前快照上被证伪；不得用参数搜索或阈值调整挽救。",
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
    if runtime.get("code_sha256") != EXPECTED_RUNTIME_CODE:
        raise RuntimeError(
            f"runtime code bundle changed vs R626D snapshot: {runtime.get('code_sha256')}"
        )
    for name, expected in EXPECTED_RUNTIME_REQUIRED_FILES.items():
        if files.get(name) != expected:
            raise RuntimeError(f"runtime code file changed vs R626D snapshot: {name}")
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
        "r626d": {
            "preregistration_sha256": sha256(R626D_PREREG),
            "result_sha256": sha256(R626D_RESULT),
            "markdown_sha256": sha256(R626D_MARKDOWN),
            "runner_sha256": sha256(R626D_RUNNER),
        },
        "r627": {
            "preregistration_sha256": sha256(R627_PREREG),
            "attempt_sha256": sha256(R627_ATTEMPT),
            "runner_sha256": sha256(R627_RUNNER),
        },
    }


def _r627_gate_definitions() -> dict[str, Any]:
    gates = EXPECTED_R627_GATES
    if set(gates) != set(EXPECTED_R627_GATES):
        raise RuntimeError("R627A gate definition key set changed")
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
            "static_equal（13 因子 rank percentile 等权均值 core_score，无宏观门控、无 support、"
            "无 fallback）作为独立 primary，是否能在当前快照上通过 R578 原始 14 条 admission gate"
            "（control 角色互换为 conditional_equal）？"
        ),
        "hypothesis": (
            "R626D 显示 conditional_equal 在 full/recent 跑输 static_equal，但 static_equal 的 "
            "validation 年化超额约 -17.36%，预计无法通过 validation_beats_conditional_control 与 "
            "validation_excess_noise_floor；R627A 以原始阈值如实检验，不因结果调整窗口或阈值。"
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "costs": list(COSTS),
        "variants": {
            "static_equal": "13 因子 rank percentile 等权均值 core_score，equal sizing（primary）",
            "conditional_equal": "R578 majority-gated score，equal sizing（control）",
        },
        "primary_variant": "static_equal",
        "control_variant": "conditional_equal",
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


def _snapshot_binding(prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    full = tree_hash(KLINE)
    if full["sha256"] != EXPECTED_KLINE_FULL_TREE:
        raise RuntimeError(f"kline tree changed vs R626D snapshot: {full['sha256']}")
    windows: dict[str, Any] = {}
    for window, (_, end) in WINDOWS.items():
        load_start = date.fromisoformat(str(prepared_matrix[window]["start"]))
        item = {
            **tree_hash(KLINE, load_start, end),
            "load_start": str(load_start),
            "load_end": str(end),
        }
        if item["sha256"] != EXPECTED_KLINE_WINDOW_TREES[window]:
            raise RuntimeError(f"kline window tree changed vs R626D: {window}")
        windows[window] = item
    pairs = R578.load_confirmed_pairs(ROOT)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = R578.confirmed_pair_hash(pairs)
    if pair_hash != EXPECTED_PAIR_HASH:
        raise RuntimeError(f"confirmed pair hash changed: {pair_hash}")
    v3 = tree_hash(V3_TIMESERIES)
    if v3["sha256"] != EXPECTED_V3_TREE:
        raise RuntimeError(f"v3 extension tree changed: {v3['sha256']}")
    membership = sha256(MEMBERSHIP)
    if membership != EXPECTED_MEMBERSHIP:
        raise RuntimeError(f"membership changed: {membership}")
    industry = sha256(INDUSTRY)
    if industry != EXPECTED_INDUSTRY:
        raise RuntimeError(f"industry changed: {industry}")
    matrix_generation = _matrix_generation()
    if matrix_generation["generation"] != EXPECTED_MATRIX_GENERATION:
        raise RuntimeError(f"matrix generation changed: {matrix_generation['generation']}")
    return {
        "kline_daily_enriched_full": full,
        "kline_daily_enriched_windows": windows,
        "v3_timeseries": v3,
        "membership_sha256": membership,
        "industry_sha256": industry,
        "confirmed_pair_count": len(pairs),
        "confirmed_pairs_sha256": pair_hash,
        "matrix_generation": matrix_generation,
        "pit_end": PIT_END,
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R627A preregistration already exists: {PREREG}")
    for source, expected in EXPECTED_SOURCE_HASHES.items():
        actual = _source_binding()[source]
        if actual != expected:
            raise RuntimeError(f"{source} published artifact bytes changed: {actual}")
    gates = _r627_gate_definitions()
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
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        input_hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for file_name in runtime_binding["required_files"]:
        safe = file_name.replace("/", "_").replace(".", "_")
        input_hashes[f"runtime_{safe}"] = runtime_binding["files"][file_name]
    for source in ("r578", "r625", "r626d", "r627"):
        for key, value in _source_binding()[source].items():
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
                "predecessor": "R627",
                "predecessor_attempt": "R627 attempt1 failed before result publication (ResearchResultEnvelope negative_knowledge item type: dict instead of str)",
                "reason": (
                    "R627 已完成全部 24 个历史回测 run，但在发布前被 ResearchResultEnvelope 的 "
                    "negative_knowledge: list[str] 类型校验拒绝，未发布 result/markdown。R627A 只修复"
                    "该发布层字段类型，不改变数据、窗口、gate、run 矩阵或任何阈值；R627 prereg/runner/"
                    "attempt 字节全部保留。"
                ),
                "data_or_gate_changed": False,
                "preserve_predecessor_artifacts": True,
            },
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "role_swap": "primary=static_equal(core_score), control=conditional_equal(score); beats_*_control checks use primary minus control",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "all_pass_research_gate_conclusion": "static_equal_admitted_on_current_snapshot",
                "any_fail_conclusion": "rejected",
                "any_fail_research_gate_conclusion": "rejected_on_current_snapshot",
                "gate_table_row_count": len(GATE_TABLE),
                "prereg_gate_key_count": len(gates),
                "gate_table_row_count_note": (
                    "max_exposure_pct 与 no_leverage 合并为一条 no_leverage_max_exposure 检查，"
                    "因此 15 个 gate 字段由 14 条 admission check 承载。"
                ),
                "primary_core_excess_semantics": (
                    "读 R578 `_gate()` 实现确认：该条不是 score-vs-core_score 的直接比较，而是 "
                    "evaluate_gate_policy_excess(primary.relative_metrics, capture_profile='defensive').hard_gates_pass。"
                    "R627A 的 primary 就是 static_equal(core_score)，因此该条直接评估 static 自身指标，适用。"
                ),
                "primary_symmetric_capture_diagnostic_semantics": (
                    "同上，实际为 evaluate_gate_policy_excess(primary.relative_metrics, capture_profile='symmetric')"
                    ".hard_gates_pass（要求 upside_capture > 1.0）；R627A 直接评估 static 自身指标，适用。"
                ),
                "five_x_policy": "R578 的 five_x_hard_rejection=false 表示 5x 仅作警告、不进入 admission；R627A 同样不把 5x 作为硬否决。",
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
            "R578 原始 14 条 admission gate 阈值逐条照搬，仅 control 角色互换为 conditional_equal",
            "primary=static_equal(core_score) 与 control=conditional_equal(score) 角色固定",
            "两 variant × full/train/validation/recent × 2x/3x/5x 共 24 run",
            "prepared matrix 在收益回测前按窗口绑定 symbols/dates/rows/close_sha256",
            "runtime code 在收益回测前绑定 engine/strategy/matrix/scoring 五个文件",
            "kline_daily_enriched 完整树与逐窗口 load_start..end 树哈希均绑定",
            "v3 extension tree、membership、industry、73 pair hash 与 R578/R625/R626D 三件套 hash 均绑定",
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
        raise RuntimeError("R627A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R627A runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _r627_gate_definitions():
        raise RuntimeError("R627A prereg gate definitions do not match frozen role-swapped R578 gates")
    expected_hashes = {
        "kline_daily_enriched_full": prereg.input_hashes["kline_daily_enriched_full"],
        "v3_timeseries": prereg.input_hashes["v3_timeseries"],
        "membership": prereg.input_hashes["membership"],
        "industry": prereg.input_hashes["industry"],
        "confirmed_pairs": prereg.input_hashes["confirmed_pairs"],
        "runtime_code_sha256": prereg.input_hashes["runtime_code_sha256"],
    }
    for source in ("r578", "r625", "r626d", "r627"):
        for key, value in _source_binding()[source].items():
            expected_hashes[f"{source}_{key}"] = prereg.input_hashes[f"{source}_{key}"]
    actual = {
        "kline_daily_enriched_full": tree_hash(KLINE)["sha256"],
        "v3_timeseries": tree_hash(V3_TIMESERIES)["sha256"],
        "membership": sha256(MEMBERSHIP),
        "industry": sha256(INDUSTRY),
        "confirmed_pairs": R578.confirmed_pair_hash(R578.load_confirmed_pairs(root)),
    }
    for source in ("r578", "r625", "r626d", "r627"):
        for key, value in _source_binding()[source].items():
            actual[f"{source}_{key}"] = value
    runtime_binding = _runtime_binding()
    actual["runtime_code_sha256"] = runtime_binding["code_sha256"]
    for key, expected in expected_hashes.items():
        if actual[key] != expected:
            raise RuntimeError(f"R627A input changed: {key}: {actual[key]} != {expected}")
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R627A runtime code bundle changed")
    for file_name in runtime_binding["required_files"]:
        if runtime_binding["files"].get(file_name) != frozen_runtime["files"].get(file_name):
            raise RuntimeError(f"R627A runtime code file changed: {file_name}")
    for window, item in prereg.parameters["snapshot_binding"]["kline_daily_enriched_windows"].items():
        current = tree_hash(
            KLINE, date.fromisoformat(item["load_start"]), date.fromisoformat(item["load_end"])
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R627A window kline tree changed: {window}")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": frozen_runtime,
    }
    if with_prepared:
        loaded = _load_panel_and_prepared(root)
        frozen = prereg.parameters["prepared_matrix_binding"]["windows"]
        if loaded["prepared_matrix"] != frozen:
            raise RuntimeError(
                f"R627A prepared matrix binding mismatch: {loaded['prepared_matrix']} != {frozen}"
            )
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
        "gate_definitions": _r627_gate_definitions(),
        "gate_table_row_count": len(GATE_TABLE),
        "prereg_gate_key_count": len(_r627_gate_definitions()),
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
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    defensive = evaluate_gate_policy_excess(
        {"id": "static_equal", "relative_metrics": primary_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": "static_equal", "relative_metrics": primary_relative},
        capture_profile="symmetric",
    )
    stress_3x = R554._period_comparison(runs["static_equal|full|3x"], hs300, equal_weight)
    stress_excess = _annualize(
        float(stress_3x["excess_hs300"]), int(stress_3x["returns_observations"])
    )
    formal = [
        runs["static_equal|full|2x"]["formal_evidence"],
        runs["static_equal|full|3x"]["formal_evidence"],
        runs["static_equal|recent|2x"]["formal_evidence"],
        runs["static_equal|validation|2x"]["formal_evidence"],
    ]
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0)
        for variant in ("static_equal", "conditional_equal")
        for cost in COSTS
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
        "full_beats_conditional_control": full_primary > full_control,
        "full_excess_annual_min": full_primary >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        "recent_beats_conditional_control": recent_primary > recent_control,
        "recent_excess_annual_positive": recent_primary > 0.0,
        "stress_3x_excess_annual_min": stress_excess >= 0.06,
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        "validation_beats_conditional_control": validation_primary > validation_control,
        "validation_excess_noise_floor": validation_primary >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in GATE_TABLE:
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
    if len(table) != len(GATE_TABLE):
        raise RuntimeError("gate table row count mismatch")
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "table": table,
        "primary_defensive_gate": defensive,
        "primary_symmetric_gate": symmetric,
        "stress_3x_excess_annual": round(stress_excess, 8),
        "max_avg_exposure_all_full_runs": round(max_avg_exposure, 8),
    }


def _subperiod_comparison(
    static_run: dict[str, Any], control_run: dict[str, Any], hs300: dict[str, float]
) -> dict[str, Any]:
    static_returns = R554._curve_returns(static_run["curve"])
    control_returns = R554._curve_returns(control_run["curve"])
    rows: list[dict[str, Any]] = []
    for label, start, end in SUBPERIODS:
        static_value = R554._period_return(static_returns, start, end)
        control_value = R554._period_return(control_returns, start, end)
        hs300_value = R554._period_return(hs300, start, end)
        rows.append(
            {
                "period": label,
                "start": str(start),
                "end": str(end),
                "static_return": round(static_value, 8),
                "conditional_return": round(control_value, 8),
                "hs300_return": round(hs300_value, 8),
                "static_excess_hs300": round(static_value - hs300_value, 8),
                "conditional_excess_hs300": round(control_value - hs300_value, 8),
                "static_minus_conditional": round(static_value - control_value, 8),
            }
        )
    spreads = [row["static_minus_conditional"] for row in rows]
    positive = [value for value in spreads if value > 0]
    best = max(rows, key=lambda row: row["static_minus_conditional"])
    worst = min(rows, key=lambda row: row["static_minus_conditional"])
    return {
        "baseline_cost": "2x",
        "rows": rows,
        "summary": {
            "period_count": len(rows),
            "periods_static_beats_conditional": len(positive),
            "periods_conditional_beats_static": len([value for value in spreads if value < 0]),
            "best_period": best["period"],
            "best_spread": best["static_minus_conditional"],
            "worst_period": worst["period"],
            "worst_spread": worst["static_minus_conditional"],
            "sum_static_minus_conditional": round(sum(spreads), 8),
            "max_positive_share": (
                round(max(positive) / sum(positive), 8) if positive else None
            ),
        },
    }


def _prior_reference() -> dict[str, Any]:
    payload = json.loads(R626D_RESULT.read_text(encoding="utf-8"))
    metrics = payload["metrics"]
    static_relative = metrics["control_relative_metrics"]
    conditional_relative = metrics["relative_metrics"]
    keep = (
        "excess_hs300_annual",
        "excess_hs300_recent",
        "validation_excess_hs300_annual",
        "excess_sharpe",
        "downside_capture",
        "upside_capture",
    )
    return {
        "r626d_result_sha256": sha256(R626D_RESULT),
        "static_equal_relative": {key: static_relative.get(key) for key in keep},
        "conditional_equal_relative": {key: conditional_relative.get(key) for key in keep},
        "static_equal_full_2x": metrics["variants"]["static_equal"]["full"]["2x"]["stats"],
        "conditional_equal_full_2x": metrics["variants"]["conditional_equal"]["full"]["2x"]["stats"],
        "static_equal_validation_2x": metrics["variants"]["static_equal"]["validation"]["stats"],
        "conditional_equal_validation_2x": metrics["variants"]["conditional_equal"]["validation"]["stats"],
        "static_equal_recent_2x": metrics["variants"]["static_equal"]["recent"]["2x"]["stats"],
        "conditional_equal_recent_2x": metrics["variants"]["conditional_equal"]["recent"]["2x"]["stats"],
    }


def _window_comparison_rows(variants: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for variant in ("static_equal", "conditional_equal"):
        for window in ("full", "train", "validation", "recent"):
            for cost in COSTS:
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
    return rows


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    candidate_panel = binding["candidate_panel"]
    runtime = binding["runtime"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    runs: dict[str, dict[str, Any]] = {}
    for variant, window, costs in RUN_MATRIX:
        if variant == "static_equal":
            score_field, sizing = "core_score", "equal"
        elif variant == "conditional_equal":
            score_field, sizing = "score", "equal"
        else:
            raise RuntimeError(f"unknown variant: {variant}")
        start, end = WINDOWS[window]
        for cost in costs:
            label = f"r627_{variant}_{window}_{cost}"
            print(f"R627A: running {variant} {window} {cost}", flush=True)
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
                raise RuntimeError(f"R627A manifest hash changed: {manifest_path}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_runtime = manifest.get("runtime") or {}
            frozen_runtime = binding["runtime_code_binding"]
            if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
                raise RuntimeError(f"R627A run code bundle mismatch: {manifest_path}")
            if manifest_runtime.get("code_files") != frozen_runtime["files"]:
                raise RuntimeError(f"R627A run code files mismatch: {manifest_path}")
            run["manifest_path"] = run["formal_evidence"]["manifest_path"]
            run["manifest_sha256"] = manifest_sha
            run["run_id"] = run["formal_evidence"]["run_id"]
            run["metrics"] = _run_metrics(run, hs300, equal_weight)
            runs[f"{variant}|{window}|{cost}"] = run

    if len(runs) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R627A run count {len(runs)} != {EXPECTED_RUN_COUNT}")

    def variant_public(variant: str) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for window in ("full", "train", "validation", "recent"):
            items: dict[str, Any] = {}
            for cost in COSTS:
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

    static_full = {cost: runs[f"static_equal|full|{cost}"] for cost in COSTS}
    static_recent = {cost: runs[f"static_equal|recent|{cost}"] for cost in COSTS}
    static_validation = runs["static_equal|validation|2x"]
    conditional_full = {cost: runs[f"conditional_equal|full|{cost}"] for cost in COSTS}
    conditional_recent = {cost: runs[f"conditional_equal|recent|{cost}"] for cost in COSTS}
    conditional_validation = runs["conditional_equal|validation|2x"]

    primary_relative = R578._relative_metrics(
        static_full["2x"], static_recent["2x"], static_validation, hs300, equal_weight
    )
    control_relative = R578._relative_metrics(
        conditional_full["2x"],
        conditional_recent["2x"],
        conditional_validation,
        hs300,
        equal_weight,
    )
    gate = _evaluate_gate(runs, primary_relative, control_relative, hs300, equal_weight)
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    research_gate_conclusion = (
        "static_equal_admitted_on_current_snapshot"
        if gate["pass"]
        else "rejected_on_current_snapshot"
    )
    failed_details = [
        {
            "gate": row["check"],
            "prereg_keys": row["prereg_keys"],
            "display": row["display"],
            "threshold": row["threshold"],
            "gap": row["gap"],
        }
        for row in gate["table"]
        if not row["pass"]
    ]
    subperiod = _subperiod_comparison(
        static_full["2x"], conditional_full["2x"], hs300
    )
    prior = _prior_reference()
    receipt = build_standard_validation_receipt(
        STANDARD_VALIDATION_DECLARATION["gbm"],
        STANDARD_VALIDATION_DECLARATION["parameter_mc"],
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R627A standard validation failed: {checked['errors']}")

    variants = {
        "static_equal": variant_public("static_equal"),
        "conditional_equal": variant_public("conditional_equal"),
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "coverage": coverage,
        "variants": variants,
        "relative_metrics": primary_relative,
        "control_relative_metrics": control_relative,
        "gate": gate,
        "failed_gates": failed_details,
        "research_gate_conclusion": research_gate_conclusion,
        "window_comparison": _window_comparison_rows(variants),
        "subperiod_comparison": subperiod,
        "prior_snapshot_reference": prior,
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
            }
            for variant in ("static_equal", "conditional_equal")
            for window in ("full", "train", "validation", "recent")
            for cost in COSTS
        ],
        "max_avg_exposure_all_full_runs": gate["max_avg_exposure_all_full_runs"],
    }
    gate_results = {
        "checks": gate["checks"],
        "failed": gate["failed"],
        "pass": gate["pass"],
        "failed_gates": failed_details,
        "gate_table": gate["table"],
        "primary_defensive_gate": gate["primary_defensive_gate"],
        "primary_symmetric_gate": gate["primary_symmetric_gate"],
        "stress_3x_excess_annual": gate["stress_3x_excess_annual"],
        "max_avg_exposure_all_full_runs": gate["max_avg_exposure_all_full_runs"],
        "research_gate_conclusion": research_gate_conclusion,
        "gate_definitions": _r627_gate_definitions(),
        "gate_table_row_count": len(GATE_TABLE),
        "prereg_gate_key_count": len(_r627_gate_definitions()),
    }
    payload_for_md = {
        "research_id": RESEARCH_ID,
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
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
                sha256(R625_RESULT),
                sha256(R626D_RESULT),
            ],
            "formal_evidence": None,
            "known_limits": KNOWN_LIMITS,
            "negative_knowledge": [
                f"{item['gate']}: {item['display']}; threshold {item['threshold']}; {item['gap']}"
                for item in failed_details
            ]
            if failed_details
            else ["none: all 14 admission checks passed"],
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
        operation="r627a_static_equal_primary_evaluation_published",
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
    lines = [
        "# R627A — static_equal 作为独立 primary 的完整 gate 评估",
        "",
        "> 研究类型：`diagnostic_simulation`。纯历史 PIT，PIT end=`2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；research_gate_conclusion=`{payload['research_gate_conclusion']}`。",
        "> R578 原 result：`admitted_for_research`（原始字节不改）；R627A 只做当前快照下的独立 primary 重验。",
        "",
        "## 结论摘要",
        "",
        f"- 14 条 admission gate：{sum(1 for value in gate['checks'].values() if value)} 通过 / {sum(1 for value in gate['checks'].values() if not value)} 失败。",
        f"- primary `static_equal` 全样本 2x 年化超额：{_fmt_percent(metrics['relative_metrics']['excess_hs300_annual'])}；近期 2x：{_fmt_percent(metrics['relative_metrics']['excess_hs300_recent'])}；验证期 2x：{_fmt_percent(metrics['relative_metrics']['validation_excess_hs300_annual'])}。",
        f"- control `conditional_equal` 全样本 2x 年化超额：{_fmt_percent(metrics['control_relative_metrics']['excess_hs300_annual'])}；近期 2x：{_fmt_percent(metrics['control_relative_metrics']['excess_hs300_recent'])}；验证期 2x：{_fmt_percent(metrics['control_relative_metrics']['validation_excess_hs300_annual'])}。",
    ]
    if gate["failed"]:
        lines.append(f"- 失败条目：{', '.join('`' + name + '`' for name in gate['failed'])}。")
    else:
        lines.append("- 失败条目：无。")
    lines += [
        "",
        "## 设计与 gate 语义",
        "",
        "- primary：`static_equal`，即 R578 `build_score_panel` 的 `core_score`（13 个因子 rank percentile 的等权均值 ×100；无宏观门控、无 support、无 fallback）。",
        "- control：`conditional_equal`，即 R578 的 `score`（majority-gated composite，equal sizing）。",
        "- 执行参数：max_positions=10，industry_cap=3，max_hold_days=60，stop_loss=-0.12，trailing_stop=None，equal sizing，entry/exit=70/40，top_rank=20。",
        "- `primary_core_excess` 与 `primary_symmetric_capture_diagnostic` 经读 R578 `_gate()` 实现确认：它们不是 score-vs-core_score 的直接比较，而是对 primary 自身 `relative_metrics` 分别做 `defensive` / `symmetric` capture profile 的 `evaluate_gate_policy_excess` 评估。R627 的 primary 就是 core_score/static_equal，因此两条均直接适用，不标 not_applicable。",
        "- 三条 `beats_*_control` 已按任务角色互换：现在均检验 `static_equal` 减 `conditional_equal` 的 spread > 0。",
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
        "## 逐窗口 × 成本：static_equal vs conditional_equal",
        "",
        "> 每个 run 的 excess/sharpe/capture 均按该 run 自己的 curve/comparison 计算。",
        "",
        "| window | cost | variant | annual_return | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | trades |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["window_comparison"]:
        lines.append(
            f"| {row['window']} | {row['cost']} | {row['variant']} | {_fmt_percent(row['annual_return'])} | {_fmt_percent(row['excess_hs300_annual'])} | {_fmt_num(row['excess_sharpe'])} | {_fmt_num(row['downside_capture'])} | {_fmt_num(row['upside_capture'])} | {row['trade_count']} |"
        )
    lines += [
        "",
        "## 14 条 admission gate 逐条判定",
        "",
        "| # | gate | prereg 字段 | 当前值 | 阈值 | 差距 | 判定 |",
        "| ---: | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for index, row in enumerate(gate["gate_table"], 1):
        threshold = (
            f"{float(row['threshold']):+.4f}"
            if isinstance(row["threshold"], (int, float)) and not isinstance(row["threshold"], bool)
            else str(row["threshold"]).lower()
        )
        lines.append(
            f"| {index} | {row['check']} | {', '.join(row['prereg_keys'])} | {row['display']} | {threshold} | {row['gap']} | {'PASS' if row['pass'] else 'FAIL'} |"
        )
    lines += ["", "## 失败条目与差距", ""]
    if gate["failed_gates"]:
        for item in gate["failed_gates"]:
            lines.append(
                f"- `{item['gate']}`: 当前 {item['display']}；阈值 {item['threshold']}；{item['gap']}。"
            )
    else:
        lines.append("- 无：14 条 admission gate 全部通过。")
    lines += [
        "",
        "## 子时段对比（full 2x 曲线，2022H2 / 2023 / 2024 / 2025 / 2026YTD）",
        "",
        "| 子时段 | static 收益 | conditional 收益 | HS300 收益 | static 超额 | conditional 超额 | static - conditional |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["subperiod_comparison"]["rows"]:
        lines.append(
            f"| {row['period']} | {_fmt_percent(row['static_return'])} | {_fmt_percent(row['conditional_return'])} | {_fmt_percent(row['hs300_return'])} | {_fmt_percent(row['static_excess_hs300'])} | {_fmt_percent(row['conditional_excess_hs300'])} | {_fmt_percent(row['static_minus_conditional'])} |"
        )
    summary = metrics["subperiod_comparison"]["summary"]
    lines += [
        "",
        f"- static 在 {summary['periods_static_beats_conditional']}/{summary['period_count']} 个子时段跑赢 conditional；最佳子时段 {summary['best_period']}（spread {summary['best_spread']:+.2%}），最差子时段 {summary['worst_period']}（spread {summary['worst_spread']:+.2%}）。",
        f"- 子时段 spread 合计 {summary['sum_static_minus_conditional']:+.2%}；最大正 spread 占全部正 spread 的比例 {summary['max_positive_share']:.2%}。" if summary["max_positive_share"] is not None else "- 子时段 spread 合计为 0 或全为负。",
        "- 解读要求：若 static 的全样本优势集中在少数子时段、而 validation（2025-01-01..2025-10-13）大幅落后，则应视为风格暴露/过拟合风险，而不是稳健 alpha。",
        "",
        "## 与 R626D 的当前快照数值核对",
        "",
        "| 指标 | R626D static | R626D conditional | R627 static | R627 conditional |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    prior = metrics["prior_snapshot_reference"]
    for label, key, formatter in (
        ("full 2x 年化超额", "excess_hs300_annual", _fmt_percent),
        ("recent 2x 年化超额", "excess_hs300_recent", _fmt_percent),
        ("validation 2x 年化超额", "validation_excess_hs300_annual", _fmt_percent),
        ("excess Sharpe（full）", "excess_sharpe", _fmt_num),
        ("downside capture（full）", "downside_capture", _fmt_num),
        ("upside capture（full）", "upside_capture", _fmt_num),
    ):
        lines.append(
            f"| {label} | {formatter(prior['static_equal_relative'].get(key))} | {formatter(prior['conditional_equal_relative'].get(key))} | {formatter(metrics['relative_metrics'].get(key))} | {formatter(metrics['control_relative_metrics'].get(key))} |"
        )
    lines += [
        "",
        "## 来源绑定",
        "",
    ]
    for source in ("r578", "r625", "r626d", "r627"):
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
    path = RESEARCH / "r627a_attempt1_failure.json"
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
        raise FileExistsError("R627 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:  # fail closed and retain evidence
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R627A failed; attempt record written to {attempt}", file=sys.stderr)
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
                        "excess_sharpe",
                        "downside_capture",
                        "upside_capture",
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
