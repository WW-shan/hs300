#!/usr/bin/env python3
"""R626A: revalidate R578's 14 admission gates on the current price snapshot."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.automation import audit_research_bindings  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R626A"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r626a_r578_current_snapshot_revalidation_preregistration.json"
)
RUNNER = "scripts/research_r626a_r578_current_snapshot_revalidation.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r626a_r578_current_snapshot_revalidation_result.json"
MARKDOWN = RESEARCH / "r626a_r578_current_snapshot_revalidation_result.md"
ATTEMPT = RESEARCH / "r626a_attempt1_runtime_failure.json"

R626_PREREG = RESEARCH / "r626_r578_current_snapshot_revalidation_preregistration.json"
R626_RUNNER = ROOT / "scripts" / "research_r626_r578_current_snapshot_revalidation.py"
R626_ATTEMPT = RESEARCH / "r626_attempt1_runtime_failure.json"

R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_MARKDOWN = RESEARCH / "r578_macro_gated_portfolio_result.md"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R625_PREREG = RESEARCH / "r625_backtest_reproducibility_audit_preregistration.json"
R625_RESULT = RESEARCH / "r625_backtest_reproducibility_audit_result.json"
R625_MARKDOWN = RESEARCH / "r625_backtest_reproducibility_audit_result.md"
R625_RUNNER = ROOT / "scripts" / "research_r625_backtest_reproducibility_audit.py"

MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
KLINE = DATA / "kline_daily_enriched"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
PIT_END = "2026-11-05"
LOAD_START = date(2019, 1, 1)

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
RUN_WINDOWS = ("full", "recent", "validation")
COSTS = ("2x", "3x", "5x")

EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_KLINE_WINDOW_TREE = (
    "a6c3f293f5ac00b10c5dc8d92c19504fc4d545ba15bfd1d47b5d9843cd704ace"
)
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_PAIRS = 73
EXPECTED_PAIRS_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_TOTAL_RUNS = 17

# R578's frozen gate document, copied verbatim.  five_x_hard_rejection is a
# disclosure policy flag, not one of the 14 evaluated admission checks.
RAW_R578_GATES: dict[str, Any] = {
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

GATE_CHECK_NAMES = (
    "primary_core_excess",
    "primary_symmetric_capture_diagnostic",
    "full_excess_annual_min",
    "recent_excess_annual_positive",
    "excess_sharpe_min",
    "downside_capture_max",
    "upside_capture_min_defensive",
    "validation_excess_noise_floor",
    "validation_beats_static_control",
    "full_beats_static_control",
    "recent_beats_static_control",
    "stress_3x_excess_annual_min",
    "formal_evidence_all_passed",
    "no_leverage_max_exposure",
)

VARIANT_SPECS: dict[str, dict[str, str]] = {
    "conditional_equal": {"score_field": "score", "sizing": "equal"},
    "static_equal": {"score_field": "core_score", "sizing": "equal"},
    "conditional_vol14": {"score_field": "score", "sizing": "vol14"},
}

RUN_MATRIX: dict[str, dict[str, tuple[str, ...]]] = {
    "conditional_equal": {
        "full": ("2x", "3x", "5x"),
        "recent": ("2x", "3x", "5x"),
        "validation": ("2x",),
    },
    "static_equal": {
        "full": ("2x", "3x", "5x"),
        "recent": ("2x", "3x", "5x"),
        "validation": ("2x",),
    },
    "conditional_vol14": {
        "full": ("2x",),
        "recent": ("2x",),
        "validation": ("2x",),
    },
}

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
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


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _window_tree_hash(root: Path, start: date, end: date) -> dict[str, Any]:
    """Hash only date partitions whose partition date falls inside [start, end]."""
    root = Path(root)
    selected: list[tuple[date, Path]] = []
    for path in sorted(root.glob("date=*/part.parquet")):
        match = re.fullmatch(r"date=(\d{4}-\d{2}-\d{2})", path.parent.name)
        if match is None:
            continue
        partition_date = date.fromisoformat(match.group(1))
        if start <= partition_date <= end:
            selected.append((partition_date, path))
    if not selected:
        raise FileNotFoundError(f"no partitions in {root} for {start}..{end}")
    digest = hashlib.sha256()
    for _, path in selected:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return {
        "sha256": digest.hexdigest(),
        "partition_count": len(selected),
        "first_partition": selected[0][0].isoformat(),
        "last_partition": selected[-1][0].isoformat(),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
    }


def _tree_summary(root: Path) -> dict[str, Any]:
    root = Path(root)
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    return {
        "sha256": _tree_hash(root),
        "partition_count": len(paths),
        "first_partition": paths[0].parent.name.removeprefix("date="),
        "last_partition": paths[-1].parent.name.removeprefix("date="),
    }


def _load_module(name: str) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


R578 = _load_module("research_r578_macro_gated_portfolio")
R542 = R578._load_module("research_r542_recent_failure_attribution")
R554 = R578._load_module("research_r554_industry_neutral_confirmation")


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": (
                "R626A 是纯历史 PIT 的 R578 admission gate 重验，不生成合成行情压力或 GBM 结论。"
            ),
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "R626A 固定 R578 的 73-pair、因子集合、宏观状态与参数，不做参数搜索。",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R626A 是 R626 attempt1 的失败修复延续：R626 在结果发布前因 Markdown 渲染 KeyError 失败，R626A 保留 R626 的 prereg/runner/attempt 字节，仅修复展示层并重跑同一数据/阈值/run 矩阵。",
        "R626A 是 diagnostic_simulation，不是新的 project_formal 证据，不是策略准入、交易建议或可生产策略。",
        "R626A 只在当前 KLINE 5416f 快照上重验 R578 的 14 条原始 admission gate；R578 原发布字节、结论与状态保持不变，不被追溯改写。",
        "R578 的旧价格快照不可恢复（data/** 不入 git）；本轮是当前快照重验，不是旧快照重建，也不声称复现旧发布的绝对水平。",
        "R625 已量化：旧/当前完整矩阵 close 有效单元中 99.66% 完全相同（344854/346023），1169 个微差，max |Δ|=0.09079；qfq 日收益 max |Δ|≈1.69e-7；R578 score 逐值一致（canonical sha256 563bab...）。",
        "R578 score 一致但收益不同，主要来自未绑定的矩阵列几何、session_ids/total_shares 与 backtest engine 代码变化；这不是因子或宏观状态定义变化。",
        "当前 HS300 membership 与 industry history 是重建代理，不是严格 PIT 历史成分；历史宇宙为当前 300 只成分股回溯投影，存在幸存者偏差。",
        "73 对来自 R577A 在同一历史样本上的确认，不是独立 OOS；R626A 不重新选择因子、pair 或阈值。",
        "Capture 为 R578 的 yearly bucket proxy（按年度 bucket 的策略均值/HS300 均值），不是日度跟踪误差或逐日 capture。",
        "R578 原实现把非 2x 的 variant comparison 字段复用为 2x comparison；R626A 为每个实际 run 单独计算 comparison，避免该展示层缺陷。",
        "5x 成本仅为 warning-only，不参与硬拒绝；2x 为基线，3x 为压力门槛。",
        "R626A 不进行前向采集、同步、定时任务、网络抓取、订单生成、纸面目标或生产启用；PIT 终点为 2026-11-05。",
        "R578.run_study 实际执行 17 个真实 _run_window（不含 GBM 合成路径）；R626A 按同一矩阵执行 17 个 run，R578 原矩阵中 validation 仅 2x、conditional_vol14 仅 2x。",
    ]


def _expected_run_specs() -> list[tuple[str, str, str]]:
    specs: list[tuple[str, str, str]] = []
    for variant in ("conditional_equal", "static_equal", "conditional_vol14"):
        for window in RUN_WINDOWS:
            for cost in RUN_MATRIX[variant][window]:
                specs.append((variant, window, cost))
    return specs


def scientific_design() -> dict[str, Any]:
    specs = _expected_run_specs()
    if len(specs) != EXPECTED_TOTAL_RUNS:
        raise RuntimeError(f"R626A run matrix count changed: {len(specs)}")
    return {
        "question": (
            "在当前 KLINE 5416f 价格快照上，R578 的 conditional_equal 主变体是否仍满足其原始 14 条 "
            "admission gate（绝对超额、Sharpe、capture、validation noise floor、相对 static_equal 对照、"
            "3x 压力、formal evidence 与无杠杆约束）？"
        ),
        "hypothesis": (
            "R625 已发现 R578 的 score 逐值一致但回测收益因价格树未绑定而显著不同；R626A 假设若不改变 "
            "R578 的任何阈值或定义，仅把回测重跑到当前快照，R578 的绝对水平 gate（尤其 "
            "validation_excess_noise_floor=-0.02）可能失败，因此原始 admitted_for_research 不能跨快照复现。"
        ),
        "study_scope": "current_snapshot_revalidation_only",
        "pit_end": PIT_END,
        "revalidation": {
            "target_round": "R578",
            "target_research_type": "project_formal",
            "target_conclusion": "admitted_for_research",
            "audit_round": "R625",
            "reason": (
                "R625 证明 R578 preregistration 未绑定 KLINE/价格树；价格重物化后 score 逐值一致但 "
                "validation/recent 收益不同，因此依赖绝对阈值的 admission 必须在当前快照上重验。"
            ),
            "preserve_r578_artifacts": True,
            "r578_original_status_unchanged": True,
        },
        "amendment": {
            "predecessor": "R626",
            "predecessor_attempt": "r626_attempt1_runtime_failure",
            "reason": (
                "R626 attempt1 completed all 17 backtest runs but failed before result publication "
                "at Markdown rendering because the renderer looked up 'old_value' instead of "
                "'old_published_value'. R626A preserves all R626 prereg/runner/attempt bytes and "
                "reruns the identical frozen design with only that presentation bug fixed."
            ),
            "preserve_predecessor_artifacts": True,
            "data_or_gate_changed": False,
        },
        "score_source": "R578.build_score_panel（未修改，未重定义因子、pair、宏观状态或权重）",
        "score_identity_policy": (
            "直接调用发布版 R578.build_score_panel；coverage 必须与 R578 发布值完全一致，"
            "canonical score sha256 必须等于 R625 记录的 563babda1e1120ac6f4fad7b194ea90ca6e45f7f2e2b91cc86418ae47161ce63。"
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "variants": {
            "conditional_equal": "R578 原 primary：majority-gated composite + equal sizing（score）",
            "conditional_vol14": "R578 原 secondary：majority-gated composite + up_vol_target_14 sizing（score）",
            "static_equal": "R578 原 control：all-factor core_score + equal sizing",
        },
        "costs": list(COSTS),
        "run_matrix": {
            "source": "R578.run_study",
            "per_variant": {
                variant: {
                    window: list(costs)
                    for window, costs in RUN_MATRIX[variant].items()
                }
                for variant in RUN_MATRIX
            },
            "total_real_runs": len(specs),
            "run_specs": [
                {"variant": variant, "window": window, "cost": cost}
                for variant, window, cost in specs
            ],
            "gbm_runs": 0,
            "notes": [
                "R578.run_study 实际只对 full/recent 各跑 2x/3x/5x，对 validation 只跑 2x；conditional_vol14 只跑 2x。",
                "R626A 严格照搬该 17-run 矩阵；train 仅在窗口定义中披露，R578.run_study 不单独跑 train。",
                "GBM 按 R626A 任务声明为 not_applicable，不执行。",
            ],
        },
        "gates": {
            **RAW_R578_GATES,
            "known_limits": _known_limits(),
            "gate_check_count": len(GATE_CHECK_NAMES),
            "gate_check_names": list(GATE_CHECK_NAMES),
            "gate_evaluator": "R578._gate / app.research.gate_policy_excess.evaluate_gate_policy_excess",
            "comparison_policy": (
                "旧发布值取 R578 result 的 metrics/gate_results；当前值取本轮同口径重跑的 "
                "R578._gate 输出；阈值逐字段照搬 R578 原 gates，不放宽。"
            ),
        },
        "standard_validation": _standard_validation_declaration(),
        "output_policy": dict(OUTPUT_POLICY),
    }


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    window_tree = _window_tree_hash(root / KLINE.relative_to(ROOT), LOAD_START, END)
    pairs = R578.load_confirmed_pairs(root)
    hashes = {
        "kline_daily_enriched": _tree_hash(root / KLINE.relative_to(ROOT)),
        "kline_daily_enriched_window": window_tree["sha256"],
        "v3_timeseries": _tree_hash(root / V3_TIMESERIES.relative_to(ROOT)),
        "membership": sha256(root / MEMBERSHIP.relative_to(ROOT)),
        "industry": sha256(root / INDUSTRY.relative_to(ROOT)),
        "confirmed_pairs": R578.confirmed_pair_hash(pairs),
        "r578_preregistration": sha256(root / R578_PREREG.relative_to(ROOT)),
        "r578_result": sha256(root / R578_RESULT.relative_to(ROOT)),
        "r578_result_markdown": sha256(root / R578_MARKDOWN.relative_to(ROOT)),
        "r578_runner": sha256(root / R578_RUNNER.relative_to(ROOT)),
        "r626_preregistration": sha256(root / R626_PREREG.relative_to(ROOT)),
        "r626_runner": sha256(root / R626_RUNNER.relative_to(ROOT)),
        "r626_attempt": sha256(root / R626_ATTEMPT.relative_to(ROOT)),
        "r625_preregistration": sha256(root / R625_PREREG.relative_to(ROOT)),
        "r625_result": sha256(root / R625_RESULT.relative_to(ROOT)),
        "r625_result_markdown": sha256(root / R625_MARKDOWN.relative_to(ROOT)),
        "r625_runner": sha256(root / R625_RUNNER.relative_to(ROOT)),
    }
    return hashes


def _assert_snapshot(
    hashes: dict[str, str], pairs: list[dict[str, Any]], root: Path = ROOT
) -> None:
    if hashes.get("kline_daily_enriched") != EXPECTED_KLINE_TREE:
        raise RuntimeError("R626A full KLINE tree hash mismatch")
    if hashes.get("kline_daily_enriched_window") != EXPECTED_KLINE_WINDOW_TREE:
        raise RuntimeError("R626A windowed KLINE tree hash mismatch")
    if hashes.get("v3_timeseries") != EXPECTED_V3_TREE:
        raise RuntimeError("R626A v3 timeseries tree hash mismatch")
    if len(pairs) != EXPECTED_PAIRS:
        raise RuntimeError(f"R626A confirmed pair count changed: {len(pairs)}")
    if R578.confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R626A confirmed pair hash mismatch")
    if hashes.get("confirmed_pairs") != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R626A confirmed pairs input hash mismatch")
    r578_prereg = json.loads(
        (Path(root) / R578_PREREG.relative_to(ROOT)).read_text(encoding="utf-8")
    )
    if r578_prereg.get("gates") != RAW_R578_GATES:
        raise RuntimeError("R578 gate document changed; refusing to revalidate a different contract")


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    prereg_path = root / RESEARCH_PREREGISTRATION
    if prereg_path.exists() or prereg_path.with_name(prereg_path.name + ".sha256").exists():
        raise FileExistsError(f"R626A preregistration already exists: {prereg_path}")
    for path in (R578_PREREG, R578_RESULT, R578_MARKDOWN, R625_PREREG, R625_RESULT, R625_MARKDOWN):
        verify_sidecar(root / path.relative_to(ROOT))
    verify_sidecar(root / R626_PREREG.relative_to(ROOT))
    verify_sidecar(root / R626_ATTEMPT.relative_to(ROOT))
    predecessor_attempt = json.loads((root / R626_ATTEMPT.relative_to(ROOT)).read_text(encoding="utf-8"))
    if predecessor_attempt.get("attempted_preregistration_sha256") != sha256(root / R626_PREREG.relative_to(ROOT)):
        raise RuntimeError("R626 predecessor preregistration hash mismatch")
    if predecessor_attempt.get("attempted_runner_sha256") != sha256(root / R626_RUNNER.relative_to(ROOT)):
        raise RuntimeError("R626 predecessor runner bytes no longer match its failed attempt")
    if predecessor_attempt.get("impact", {}).get("result_published") is not False:
        raise RuntimeError("R626 predecessor attempt did not fail closed")
    if (root / "data/factor_research/research/r626_r578_current_snapshot_revalidation_result.json").exists():
        raise RuntimeError("R626 predecessor unexpectedly published a result")
    if json.loads((root / R578_RESULT.relative_to(ROOT)).read_text(encoding="utf-8")).get("conclusion") != "admitted_for_research":
        raise RuntimeError("R578 published conclusion is not admitted_for_research")
    if json.loads((root / R578_RESULT.relative_to(ROOT)).read_text(encoding="utf-8")).get("gate_results", {}).get("pass") is not True:
        raise RuntimeError("R578 published gate did not pass")
    pairs = R578.load_confirmed_pairs(root)
    hashes = _input_hashes(root)
    _assert_snapshot(hashes, pairs)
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
        "data_source": "project_historical_kline_5416f_r578_revalidation_pit_to_2026_11_05",
        "input_hashes": hashes,
        "parameters": design,
        "sample": {
            **design["windows"],
            "pit_end": PIT_END,
            "pair_source": "R578.load_confirmed_pairs",
            "pair_count": EXPECTED_PAIRS,
            "pair_hash": EXPECTED_PAIRS_HASH,
            "kline_source": str(KLINE.relative_to(ROOT)),
            "kline_window_start": str(LOAD_START),
            "kline_window_end": str(END),
            "factor_source": str(V3_TIMESERIES.relative_to(ROOT)),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "R626 的 prereg/runner/attempt1 字节均保留并通过 sidecar/hash 校验；R626 未发布 result",
            "R578 原 16-key gate 文档逐字段等于 RAW_R578_GATES；5x 只披露，不作硬拒绝",
            "R578 原 14 条 _gate check 名称与顺序完整保留",
            "kline_daily_enriched 完整树哈希 = 5416f...",
            "kline_daily_enriched 窗口树哈希覆盖 load_start=2019-01-01..end=2026-11-05",
            "v3 extension timeseries 树哈希 = 735a...",
            "73-pair confirmed pair hash = 913e...",
            "R578 score identity：coverage 完全一致且 canonical score sha256 = 563bab...",
            "按 R578.run_study 原矩阵执行 17 个真实 run；validation 仅 2x、conditional_vol14 仅 2x",
            "每个 run 均要求 formal evidence persistence=saved、lookahead=passed、execution_timing=passed",
            "用 R578._gate 原实现逐条判 14 条 gate，阈值不放宽",
            "14 条全过时研究 gate 结论 = revalidated_on_current_snapshot，最终结论仍为 diagnostic_only",
            "任一失败时结论 = rejected，并列出失败条目与 gap",
            "不修改 R578/R625 已发布字节；不生成 active version、订单、纸面目标或生产启用",
            "无前向采集、同步、定时任务、网络抓取；PIT 终点 2026-11-05",
        ],
        "output_policy": dict(OUTPUT_POLICY),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(prereg_path, raw)
    return prereg_path


def _verify_binding(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    prereg_path = root / RESEARCH_PREREGISTRATION
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R626A runner hash no longer matches preregistration")
    for path in (R578_PREREG, R578_RESULT, R578_MARKDOWN, R625_PREREG, R625_RESULT, R625_MARKDOWN):
        verify_sidecar(root / path.relative_to(ROOT))
    verify_sidecar(root / R626_PREREG.relative_to(ROOT))
    verify_sidecar(root / R626_ATTEMPT.relative_to(ROOT))
    predecessor_attempt = json.loads((root / R626_ATTEMPT.relative_to(ROOT)).read_text(encoding="utf-8"))
    if predecessor_attempt.get("attempted_preregistration_sha256") != sha256(root / R626_PREREG.relative_to(ROOT)):
        raise RuntimeError("R626A predecessor preregistration hash mismatch")
    if predecessor_attempt.get("attempted_runner_sha256") != sha256(root / R626_RUNNER.relative_to(ROOT)):
        raise RuntimeError("R626A predecessor runner bytes no longer match its failed attempt")
    if predecessor_attempt.get("impact", {}).get("result_published") is not False:
        raise RuntimeError("R626A predecessor attempt did not fail closed")
    hashes = _input_hashes(root)
    for name, digest in hashes.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R626A input changed: {name}")
    pairs = R578.load_confirmed_pairs(root)
    _assert_snapshot(hashes, pairs)
    if prereg["parameters"] != scientific_design():
        raise RuntimeError("R626A scientific design changed after preregistration")
    if prereg.get("output_policy") != OUTPUT_POLICY:
        raise RuntimeError("R626A output policy changed")
    return {
        "preregistration": prereg,
        "preregistration_sha256": prereg_hash,
        "input_hashes": hashes,
        "pairs": pairs,
    }


def _formal_ok(evidence: dict[str, Any] | None) -> bool:
    return bool(
        evidence
        and evidence.get("persistence") == "saved"
        and evidence.get("lookahead") == "passed"
        and evidence.get("execution_timing") == "passed"
    )


def _period_metrics(run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]) -> dict[str, Any]:
    comparison = R554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    excess_annual = R578._annualize(float(comparison["excess_hs300"]), observations)
    strategy_annual = float(run["stats"].get("annual_return") or 0.0)
    strategy_sharpe = float(run["stats"].get("sharpe") or 0.0)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None
    excess_sharpe = (
        excess_annual / vol_proxy
        if vol_proxy is not None and vol_proxy > 0
        else None
    )
    downside, upside = R578._capture_proxy(comparison)
    return {
        "strategy_total_return": comparison["strategy_return"],
        "strategy_annual_return": run["stats"].get("annual_return"),
        "hs300_total_return": comparison["hs300_return"],
        "equal_weight_hs300_total_return": comparison["equal_weight_hs300_return"],
        "excess_hs300_total": comparison["excess_hs300"],
        "excess_hs300_annual": round(excess_annual, 10),
        "sharpe": run["stats"].get("sharpe"),
        "excess_sharpe": round(excess_sharpe, 10) if excess_sharpe is not None else None,
        "excess_sharpe_not_defined_reason": (
            None
            if excess_sharpe is not None
            else "strategy_annual_return / strategy_sharpe vol proxy unavailable (sharpe <= 0 or annual <= 0)"
        ),
        "downside_capture": round(downside, 10) if downside is not None else None,
        "upside_capture": round(upside, 10) if upside is not None else None,
        "max_drawdown": run["stats"].get("max_drawdown"),
        "avg_exposure": run["stats"].get("avg_exposure"),
        "trade_count": int(run["trade_count"]),
        "returns_observations": observations,
        "curve_sha256": comparison["curve_sha256"],
        "comparison": comparison,
    }


def _score_identity(panel: pl.DataFrame, coverage: dict[str, Any], r625_result: dict[str, Any]) -> dict[str, Any]:
    digest = hashlib.sha256()
    rows = 0
    for symbol, day, score in (
        panel.select("symbol", "date", "score").sort(["date", "symbol"]).iter_rows()
    ):
        value = "null" if score is None else float(score).hex()
        digest.update(f"{symbol}\0{day}\0{value}\n".encode())
        rows += 1
    r578 = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    published_coverage = (r578.get("metrics") or {}).get("coverage") or {}
    comparable = {
        "rows": int(coverage["rows"]),
        "score_non_null": int(coverage["score_non_null"]),
        "core_non_null": int(coverage["core_non_null"]),
        "date_min": str(coverage["date_min"]),
        "date_max": str(coverage["date_max"]),
        "active_factor_mean": float(coverage["active_factor_mean"]),
        "active_factor_min": int(coverage["active_factor_min"]),
        "active_factor_max": int(coverage["active_factor_max"]),
    }
    coverage_delta = {
        key: (
            abs(float(comparable[key]) - float(published_coverage[key]))
            if isinstance(comparable[key], (int, float))
            else 0.0 if comparable[key] == published_coverage.get(key) else float("inf")
        )
        for key in comparable
    }
    r625_identity = (r625_result.get("metrics") or {}).get("score_identity") or {}
    canonical = digest.hexdigest()
    return {
        "builder": "R578.build_score_panel",
        "rows": rows,
        "coverage": comparable,
        "published_r578_coverage": {key: published_coverage.get(key) for key in comparable},
        "coverage_equal": max(coverage_delta.values(), default=0.0) == 0.0,
        "max_abs_coverage_delta": round(max(coverage_delta.values(), default=0.0), 10),
        "canonical_score_sha256": canonical,
        "r625_canonical_score_sha256": r625_identity.get("canonical_score_sha256"),
        "r625_identity_equal": canonical == r625_identity.get("canonical_score_sha256"),
        "pass": max(coverage_delta.values(), default=0.0) == 0.0
        and canonical == r625_identity.get("canonical_score_sha256"),
    }


def _old_gate_reference(r578_result: dict[str, Any]) -> dict[str, Any]:
    metrics = r578_result["metrics"]
    variants = metrics["variants"]["conditional_equal"]

    def run_row(window: str, cost: str) -> dict[str, Any]:
        rows = variants[window]
        if isinstance(rows, dict) and "stats" in rows:
            if str(rows.get("cost")) != cost:
                raise RuntimeError(f"R578 validation cost mismatch: {rows.get('cost')} != {cost}")
            return rows
        return rows[cost]

    full_rows = {cost: run_row("full", cost) for cost in COSTS}
    max_avg_exposure = max(float(row["stats"].get("avg_exposure") or 0.0) for row in full_rows.values())
    formal_rows = [
        full_rows["2x"], full_rows["3x"], run_row("recent", "2x"), run_row("validation", "2x")
    ]
    return {
        "result_sha256": sha256(R578_RESULT),
        "preregistration_sha256": sha256(R578_PREREG),
        "conclusion": r578_result.get("conclusion"),
        "gate_pass": (r578_result.get("gate_results") or {}).get("pass"),
        "relative_metrics": metrics["relative_metrics"],
        "control_relative_metrics": metrics["control_relative_metrics"],
        "vol14_relative_metrics": metrics["vol14_relative_metrics"],
        "stress_3x_excess_annual": (r578_result.get("gate_results") or {}).get("stress_3x_excess_annual"),
        "gate_checks": (r578_result.get("gate_results") or {}).get("checks"),
        "primary_defensive_gate": (r578_result.get("gate_results") or {}).get("primary_defensive_gate"),
        "primary_symmetric_gate": (r578_result.get("gate_results") or {}).get("primary_symmetric_gate"),
        "max_avg_exposure_full": max_avg_exposure,
        "formal_evidence_all_passed": all(_formal_ok(row.get("formal_evidence")) for row in formal_rows),
        "formal_rows_checked": 4,
        "variant_rows": {
            "conditional_equal": variants,
            "static_equal": metrics["variants"]["static_equal"],
            "conditional_vol14": metrics["variants"]["conditional_vol14"],
        },
    }


def _r625_reference(r625_result: dict[str, Any]) -> dict[str, Any]:
    price = (r625_result.get("metrics") or {}).get("price_difference") or {}
    close = (price.get("cell_diff") or {}).get("close") or {}
    close_return = (price.get("return_diff") or {}).get("close") or {}
    control = (r625_result.get("metrics") or {}).get("control_runs") or {}
    rows = control.get("runs") or []
    by_key = {(row["window"], row["cost"]): row for row in rows}
    validation = by_key.get(("validation", "2x")) or {}
    recent = by_key.get(("recent", "2x")) or {}
    score = (r625_result.get("metrics") or {}).get("score_identity") or {}
    return {
        "result_sha256": sha256(R625_RESULT),
        "preregistration_sha256": sha256(R625_PREREG),
        "close_both_valid_cells": close.get("both_valid_cells"),
        "close_exact_equal_cells": close.get("exact_equal_cells"),
        "close_exact_equal_ratio": close.get("exact_equal_ratio"),
        "close_micro_diff_cells": (
            int(close["both_valid_cells"]) - int(close["exact_equal_cells"])
            if close.get("both_valid_cells") is not None and close.get("exact_equal_cells") is not None
            else None
        ),
        "close_max_abs_diff": close.get("max_abs_diff"),
        "close_return_max_abs_diff": close_return.get("max_abs_return_diff"),
        "score_canonical_sha256": score.get("canonical_score_sha256"),
        "score_identity_pass": score.get("pass"),
        "validation_excess_annual_r625": validation.get("excess_hs300_annual"),
        "recent_excess_annual_r625": recent.get("excess_hs300_annual"),
        "validation_run_id_r625": validation.get("run_id"),
        "recent_run_id_r625": recent.get("run_id"),
    }


def _fmt_pct(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):+.2%}"


def _fmt_ratio(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}"


def _gate_row(
    *,
    gate: str,
    old_value: Any,
    current_value: Any,
    threshold: str,
    old_pass: bool,
    new_pass: bool,
    value_kind: str,
    old_reference: Any = None,
    current_reference: Any = None,
    delta_vs_threshold: float | None = None,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row = {
        "gate": gate,
        "old_published_value": old_value,
        "current_value": current_value,
        "threshold": threshold,
        "old_pass": bool(old_pass),
        "new_pass": bool(new_pass),
        "value_kind": value_kind,
        "old_reference_value": old_reference,
        "current_reference_value": current_reference,
        "delta_vs_threshold": (
            round(float(delta_vs_threshold), 10) if delta_vs_threshold is not None else None
        ),
        "detail": detail or {},
    }
    if not new_pass:
        if value_kind == "pct" and delta_vs_threshold is not None:
            row["failure_gap"] = f"{abs(float(delta_vs_threshold)):.2%} below threshold"
        elif value_kind == "ratio" and delta_vs_threshold is not None:
            row["failure_gap"] = f"{abs(float(delta_vs_threshold)):.4f} away from threshold"
        elif value_kind == "beats":
            row["failure_gap"] = (
                f"primary minus control = {_fmt_pct(delta_vs_threshold)}"
                if delta_vs_threshold is not None
                else "primary does not beat control"
            )
        elif value_kind == "composite":
            failed = [
                name for name, passed in (detail or {}).get("current_subgates", {}).items() if not passed
            ]
            row["failure_gap"] = "failed subgates: " + ", ".join(failed) if failed else "composite gate failed"
        else:
            row["failure_gap"] = "gate failed"
    else:
        row["failure_gap"] = None
    return row


def _admission_gate_rows(
    old: dict[str, Any],
    current_gate: dict[str, Any],
    current_relative: dict[str, Any],
    current_control: dict[str, Any],
    current_max_avg_exposure: float,
) -> list[dict[str, Any]]:
    old_rel = old["relative_metrics"]
    old_ctrl = old["control_relative_metrics"]
    old_checks = old["gate_checks"]
    checks = current_gate["checks"]
    rows: list[dict[str, Any]] = []

    def composite(name: str, old_gate: dict[str, Any], current_gate_detail: dict[str, Any]) -> None:
        old_sub = old_gate.get("gates") or {}
        cur_sub = current_gate_detail.get("gates") or {}
        old_count = sum(bool(v) for v in old_sub.values())
        cur_count = sum(bool(v) for v in cur_sub.values())
        rows.append(
            _gate_row(
                gate=name,
                old_value=f"{'pass' if old_checks[name] else 'fail'} ({old_count}/5)",
                current_value=f"{'pass' if checks[name] else 'fail'} ({cur_count}/5)",
                threshold="excess-v1 " + ("defensive" if name == "primary_core_excess" else "symmetric") + " (5 sub-gates)",
                old_pass=bool(old_checks[name]),
                new_pass=bool(checks[name]),
                value_kind="composite",
                detail={
                    "old_subgates": old_sub,
                    "current_subgates": cur_sub,
                    "old_metrics": old_gate.get("metrics"),
                    "current_metrics": current_gate_detail.get("metrics"),
                },
            )
        )

    composite("primary_core_excess", old["primary_defensive_gate"], current_gate["primary_defensive_gate"])
    composite(
        "primary_symmetric_capture_diagnostic",
        old["primary_symmetric_gate"],
        current_gate["primary_symmetric_gate"],
    )

    rows.append(
        _gate_row(
            gate="full_excess_annual_min",
            old_value=old_rel["excess_hs300_annual"],
            current_value=current_relative["excess_hs300_annual"],
            threshold=">= 0.08",
            old_pass=bool(old_checks["full_excess_annual_min"]),
            new_pass=bool(checks["full_excess_annual_min"]),
            value_kind="pct",
            delta_vs_threshold=float(current_relative["excess_hs300_annual"]) - 0.08,
            detail={"threshold_value": 0.08, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="recent_excess_annual_positive",
            old_value=old_rel["excess_hs300_recent"],
            current_value=current_relative["excess_hs300_recent"],
            threshold="> 0.0",
            old_pass=bool(old_checks["recent_excess_annual_positive"]),
            new_pass=bool(checks["recent_excess_annual_positive"]),
            value_kind="pct",
            delta_vs_threshold=float(current_relative["excess_hs300_recent"]) - 0.0,
            detail={"threshold_value": 0.0, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="excess_sharpe_min",
            old_value=old_rel["excess_sharpe"],
            current_value=current_relative["excess_sharpe"],
            threshold=">= 0.4",
            old_pass=bool(old_checks["excess_sharpe_min"]),
            new_pass=bool(checks["excess_sharpe_min"]),
            value_kind="ratio",
            delta_vs_threshold=(
                float(current_relative["excess_sharpe"]) - 0.4
                if current_relative.get("excess_sharpe") is not None
                else None
            ),
            detail={"threshold_value": 0.4, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="downside_capture_max",
            old_value=old_rel["downside_capture"],
            current_value=current_relative["downside_capture"],
            threshold="< 1.0",
            old_pass=bool(old_checks["downside_capture_max"]),
            new_pass=bool(checks["downside_capture_max"]),
            value_kind="ratio",
            delta_vs_threshold=(
                float(current_relative["downside_capture"]) - 1.0
                if current_relative.get("downside_capture") is not None
                else None
            ),
            detail={"threshold_value": 1.0, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="upside_capture_min_defensive",
            old_value=old_rel["upside_capture"],
            current_value=current_relative["upside_capture"],
            threshold="> 0.0",
            old_pass=bool(old_checks["upside_capture_min_defensive"]),
            new_pass=bool(checks["upside_capture_min_defensive"]),
            value_kind="ratio",
            delta_vs_threshold=(
                float(current_relative["upside_capture"]) - 0.0
                if current_relative.get("upside_capture") is not None
                else None
            ),
            detail={"threshold_value": 0.0, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="validation_excess_noise_floor",
            old_value=old_rel["validation_excess_hs300_annual"],
            current_value=current_relative["validation_excess_hs300_annual"],
            threshold=">= -0.02",
            old_pass=bool(old_checks["validation_excess_noise_floor"]),
            new_pass=bool(checks["validation_excess_noise_floor"]),
            value_kind="pct",
            delta_vs_threshold=float(current_relative["validation_excess_hs300_annual"]) - (-0.02),
            detail={"threshold_value": -0.02, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="validation_beats_static_control",
            old_value=old_rel["validation_excess_hs300_annual"],
            current_value=current_relative["validation_excess_hs300_annual"],
            threshold="> static_equal validation excess",
            old_pass=bool(old_checks["validation_beats_static_control"]),
            new_pass=bool(checks["validation_beats_static_control"]),
            value_kind="beats",
            old_reference=old_ctrl["validation_excess_hs300_annual"],
            current_reference=current_control["validation_excess_hs300_annual"],
            delta_vs_threshold=float(current_relative["validation_excess_hs300_annual"])
            - float(current_control["validation_excess_hs300_annual"]),
            detail={"delta_definition": "primary - static_equal"},
        )
    )
    rows.append(
        _gate_row(
            gate="full_beats_static_control",
            old_value=old_rel["excess_hs300_annual"],
            current_value=current_relative["excess_hs300_annual"],
            threshold="> static_equal full excess",
            old_pass=bool(old_checks["full_beats_static_control"]),
            new_pass=bool(checks["full_beats_static_control"]),
            value_kind="beats",
            old_reference=old_ctrl["excess_hs300_annual"],
            current_reference=current_control["excess_hs300_annual"],
            delta_vs_threshold=float(current_relative["excess_hs300_annual"])
            - float(current_control["excess_hs300_annual"]),
            detail={"delta_definition": "primary - static_equal"},
        )
    )
    rows.append(
        _gate_row(
            gate="recent_beats_static_control",
            old_value=old_rel["excess_hs300_recent"],
            current_value=current_relative["excess_hs300_recent"],
            threshold="> static_equal recent excess",
            old_pass=bool(old_checks["recent_beats_static_control"]),
            new_pass=bool(checks["recent_beats_static_control"]),
            value_kind="beats",
            old_reference=old_ctrl["excess_hs300_recent"],
            current_reference=current_control["excess_hs300_recent"],
            delta_vs_threshold=float(current_relative["excess_hs300_recent"])
            - float(current_control["excess_hs300_recent"]),
            detail={"delta_definition": "primary - static_equal"},
        )
    )
    rows.append(
        _gate_row(
            gate="stress_3x_excess_annual_min",
            old_value=old["stress_3x_excess_annual"],
            current_value=current_gate["stress_3x_excess_annual"],
            threshold=">= 0.06",
            old_pass=bool(old_checks["stress_3x_excess_annual_min"]),
            new_pass=bool(checks["stress_3x_excess_annual_min"]),
            value_kind="pct",
            delta_vs_threshold=float(current_gate["stress_3x_excess_annual"]) - 0.06,
            detail={"threshold_value": 0.06, "delta_definition": "current - threshold"},
        )
    )
    rows.append(
        _gate_row(
            gate="formal_evidence_all_passed",
            old_value="4/4" if old["formal_evidence_all_passed"] else "failed",
            current_value="4/4" if checks["formal_evidence_all_passed"] else "failed",
            threshold="all saved / lookahead passed / execution timing passed",
            old_pass=bool(old_checks["formal_evidence_all_passed"]),
            new_pass=bool(checks["formal_evidence_all_passed"]),
            value_kind="formal",
            detail={"rows_checked": 4},
        )
    )
    rows.append(
        _gate_row(
            gate="no_leverage_max_exposure",
            old_value=old["max_avg_exposure_full"],
            current_value=current_max_avg_exposure,
            threshold="avg_exposure <= 1.0 (all conditional_equal full runs)",
            old_pass=bool(old_checks["no_leverage_max_exposure"]),
            new_pass=bool(checks["no_leverage_max_exposure"]),
            value_kind="ratio",
            delta_vs_threshold=float(current_max_avg_exposure) - 1.0,
            detail={
                "raw_gate_no_leverage": True,
                "raw_gate_max_exposure_pct": 1.0,
                "r578_evaluator_check": "avg_exposure <= 1.0 across conditional_equal full runs",
            },
        )
    )
    if tuple(row["gate"] for row in rows) != GATE_CHECK_NAMES:
        raise RuntimeError("R626A admission gate row order/name mismatch")
    return rows


def _run_inventory_entry(
    *,
    variant: str,
    window: str,
    cost: str,
    run: dict[str, Any],
    metrics: dict[str, Any],
    prepared_summary: dict[str, Any],
) -> dict[str, Any]:
    evidence = run.get("formal_evidence") or {}
    manifest_path = evidence.get("manifest_path")
    if not manifest_path:
        raise RuntimeError(f"R626A {variant}/{window}/{cost}: missing manifest path")
    manifest_file = DATA / manifest_path
    manifest_sha256 = sha256(manifest_file)
    if manifest_sha256 != evidence.get("manifest_sha256"):
        raise RuntimeError(f"R626A {variant}/{window}/{cost}: manifest hash changed")
    if not _formal_ok(evidence):
        raise RuntimeError(f"R626A {variant}/{window}/{cost}: formal evidence incomplete")
    return {
        "variant": variant,
        "window": window,
        "cost": cost,
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "run_id": evidence.get("run_id"),
        "manifest_path": manifest_path,
        "manifest_sha256": manifest_sha256,
        "trade_count": int(run["trade_count"]),
        "stats": run["stats"],
        "returns_observations": metrics["returns_observations"],
        "curve_sha256": metrics["curve_sha256"],
        "prepared_matrix": prepared_summary,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    print("R626A: building R578 score panel", flush=True)
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    print(
        f"R626A: score rows={coverage['rows']} dates={coverage['date_min']}..{coverage['date_max']}",
        flush=True,
    )
    r625_result = json.loads((root / R625_RESULT.relative_to(ROOT)).read_text(encoding="utf-8"))
    old_reference = _old_gate_reference(json.loads((root / R578_RESULT.relative_to(ROOT)).read_text(encoding="utf-8")))
    r625_reference = _r625_reference(r625_result)
    score_identity = _score_identity(panel, coverage, r625_result)
    if not score_identity["pass"]:
        raise RuntimeError("R626A R578 score identity failed")

    print("R626A: building runtime", flush=True)
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    prepared_by_window: dict[str, Any] = {}
    prepared_summary: dict[str, dict[str, Any]] = {}
    for window in RUN_WINDOWS:
        start, end = WINDOWS[window]
        print(f"R626A: preparing {window} matrix {start}..{end}", flush=True)
        prepared = R578._prepare(runtime, service, panel, start, end)
        prepared_by_window[window] = prepared
        market = prepared.market_data
        prepared_summary[window] = {
            "symbols": len(market.symbols),
            "dates": len(market.timestamp_labels),
            "start": market.timestamp_labels[0] if market.timestamp_labels else None,
            "end": market.timestamp_labels[-1] if market.timestamp_labels else None,
        }

    runs: dict[tuple[str, str, str], dict[str, Any]] = {}
    metrics: dict[tuple[str, str, str], dict[str, Any]] = {}
    inventory: list[dict[str, Any]] = []

    specs = _expected_run_specs()
    if len(specs) != EXPECTED_TOTAL_RUNS:
        raise RuntimeError("R626A run count does not match the frozen matrix")
    for index, (variant, window, cost) in enumerate(specs, start=1):
        start, end = WINDOWS[window]
        variant_spec = VARIANT_SPECS[variant]
        label = f"r626a_{variant}_{window}_{cost}"
        print(
            f"R626A: run {index}/{len(specs)} {variant} {window} {cost}",
            flush=True,
        )
        run = R578._run_window(
            runtime,
            service,
            prepared_by_window[window],
            score_field=variant_spec["score_field"],
            sizing=variant_spec["sizing"],
            start=start,
            end=end,
            cost_label=cost,
            label=label,
        )
        metric = _period_metrics(run, hs300, equal_weight)
        runs[(variant, window, cost)] = run
        metrics[(variant, window, cost)] = metric
        inventory.append(
            _run_inventory_entry(
                variant=variant,
                window=window,
                cost=cost,
                run=run,
                metrics=metric,
                prepared_summary=prepared_summary[window],
            )
        )
        print(
            f"R626A: {variant}/{window}/{cost} excess={metric['excess_hs300_annual']:.4f} "
            f"sharpe={metric['sharpe']} trades={metric['trade_count']}",
            flush=True,
        )

    if len(inventory) != EXPECTED_TOTAL_RUNS:
        raise RuntimeError(f"R626A run inventory count mismatch: {len(inventory)}")
    def relative_for(variant: str) -> dict[str, Any]:
        return R578._relative_metrics(
            runs[(variant, "full", "2x")],
            runs[(variant, "recent", "2x")],
            runs[(variant, "validation", "2x")],
            hs300,
            equal_weight,
        )

    primary_relative = relative_for("conditional_equal")
    control_relative = relative_for("static_equal")
    vol14_relative = relative_for("conditional_vol14")
    conditional_full = {cost: runs[("conditional_equal", "full", cost)] for cost in COSTS}
    conditional_recent = {cost: runs[("conditional_equal", "recent", cost)] for cost in COSTS}
    conditional_validation = runs[("conditional_equal", "validation", "2x")]

    gate = R578._gate(
        {"relative": primary_relative},
        {"relative": control_relative},
        conditional_full,
        {"2x": conditional_validation},
        {"2x": conditional_recent["2x"]},
        hs300,
        equal_weight,
    )
    if tuple(gate["checks"].keys()) != GATE_CHECK_NAMES:
        raise RuntimeError("R626A R578._gate returned unexpected check names")

    current_max_avg_exposure = max(
        float(conditional_full[cost]["stats"].get("avg_exposure") or 0.0) for cost in COSTS
    )
    admission_gates = _admission_gate_rows(
        old_reference,
        gate,
        primary_relative,
        control_relative,
        current_max_avg_exposure,
    )
    failed = [row["gate"] for row in admission_gates if not row["new_pass"]]
    if set(failed) != set(gate["failed"]):
        raise RuntimeError(
            f"R626A gate row failure mismatch: rows={failed} gate={gate['failed']}"
        )
    passed_count = len(admission_gates) - len(failed)
    all_pass = passed_count == len(admission_gates)
    research_gate_conclusion = (
        "revalidated_on_current_snapshot" if all_pass else "rejected_on_current_snapshot"
    )
    conclusion = "diagnostic_only" if all_pass else "rejected"

    # Cross-check the two R625 control rows that use exactly the same window/cost.
    cross_rows = []
    for window in ("validation", "recent"):
        r625_row = next(
            row
            for row in (r625_result.get("metrics", {}).get("control_runs", {}).get("runs") or [])
            if row.get("window") == window and row.get("cost") == "2x"
        )
        observed = metrics[("conditional_equal", window, "2x")]
        delta = float(observed["excess_hs300_annual"]) - float(r625_row["excess_hs300_annual"])
        cross_rows.append(
            {
                "window": window,
                "cost": "2x",
                "r625_run_id": r625_row.get("run_id"),
                "r626a_run_id": runs[("conditional_equal", window, "2x")]["formal_evidence"].get("run_id"),
                "r625_excess_hs300_annual": r625_row.get("excess_hs300_annual"),
                "r626a_excess_hs300_annual": observed["excess_hs300_annual"],
                "delta": round(delta, 12),
                "r625_curve_sha256": r625_row.get("curve_sha256"),
                "r626a_curve_sha256": observed["curve_sha256"],
                "curve_equal": r625_row.get("curve_sha256") == observed["curve_sha256"],
            }
        )
        if abs(delta) > 1e-8:
            raise RuntimeError(
                f"R626A R625 control cross-check mismatch for {window} 2x: delta={delta}"
            )
    r625_cross_check = {
        "rows": cross_rows,
        "pass": all(abs(row["delta"]) <= 1e-8 for row in cross_rows),
    }

    standard_validation = build_standard_validation_receipt(
        _standard_validation_declaration()["gbm"],
        _standard_validation_declaration()["parameter_mc"],
        artifacts=[],
    )
    validation_check = check_standard_validation_constraints(
        standard_validation, research_type=RESEARCH_TYPE
    )
    if not validation_check["pass"]:
        raise RuntimeError(f"R626A standard validation declaration invalid: {validation_check}")

    variant_public: dict[str, Any] = {}
    for variant in ("conditional_equal", "static_equal", "conditional_vol14"):
        variant_public[variant] = {}
        for window in RUN_WINDOWS:
            variant_public[variant][window] = {}
            for cost in RUN_MATRIX[variant][window]:
                run = runs[(variant, window, cost)]
                variant_public[variant][window][cost] = {
                    "label": run["label"],
                    "start": run["start"],
                    "end": run["end"],
                    "cost": cost,
                    "stats": run["stats"],
                    "trade_count": run["trade_count"],
                    "formal_evidence": run["formal_evidence"],
                    "metrics": {
                        key: metrics[(variant, window, cost)].get(key)
                        for key in (
                            "strategy_total_return",
                            "strategy_annual_return",
                            "hs300_total_return",
                            "excess_hs300_total",
                            "excess_hs300_annual",
                            "sharpe",
                            "excess_sharpe",
                            "downside_capture",
                            "upside_capture",
                            "max_drawdown",
                            "avg_exposure",
                            "trade_count",
                            "returns_observations",
                            "curve_sha256",
                        )
                    },
                    "comparison": metrics[(variant, window, cost)]["comparison"],
                }

    variant_metrics = {
        variant: {
            window: {
                cost: metrics[(variant, window, cost)]
                for cost in RUN_MATRIX[variant][window]
            }
            for window in RUN_WINDOWS
        }
        for variant in ("conditional_equal", "static_equal", "conditional_vol14")
    }

    run_inventory = {
        "expected_total_runs": EXPECTED_TOTAL_RUNS,
        "actual_total_runs": len(inventory),
        "formal_evidence_all_passed": all(
            _formal_ok(runs[(variant, window, cost)]["formal_evidence"])
            for variant, window, cost in specs
        ),
        "runs": inventory,
        "matrix": {
            variant: {
                window: list(costs) for window, costs in RUN_MATRIX[variant].items()
            }
            for variant in RUN_MATRIX
        },
    }
    if run_inventory["actual_total_runs"] != EXPECTED_TOTAL_RUNS:
        raise RuntimeError("R626A published run count mismatch")
    if not run_inventory["formal_evidence_all_passed"]:
        raise RuntimeError("R626A formal evidence incomplete")

    price_snapshot = {
        "kline_daily_enriched_full": _tree_summary(root / KLINE.relative_to(ROOT)),
        "kline_daily_enriched_window": _window_tree_hash(root / KLINE.relative_to(ROOT), LOAD_START, END),
        "v3_timeseries": _tree_summary(root / V3_TIMESERIES.relative_to(ROOT)),
        "membership_sha256": sha256(root / MEMBERSHIP.relative_to(ROOT)),
        "industry_sha256": sha256(root / INDUSTRY.relative_to(ROOT)),
        "confirmed_pairs": EXPECTED_PAIRS,
        "confirmed_pairs_sha256": EXPECTED_PAIRS_HASH,
        "pit_end": PIT_END,
        "price_basis": "qfq enriched daily kline with raw_close preserved",
        "universe_policy": "current HS300 constituent projection over historical dates (survivorship bias disclosed)",
    }

    negative: list[str] = []
    if failed:
        for row in admission_gates:
            if row["new_pass"]:
                continue
            negative.append(
                f"{row['gate']} 未通过：当前值 {row['current_value']} vs 阈值 {row['threshold']}；"
                f"{row.get('failure_gap') or '见 gate 明细'}"
            )
    else:
        negative.append(
            "14 条 R578 原始 admission gate 在当前快照全部通过；R578 仍保持原发布状态，但 R626A 仍是当前快照诊断性重验，不是新的 project_formal 准入。"
        )
    negative.append(
        "R578 原 preregistration 未绑定 KLINE/价格树，旧发布绝对水平不可跨快照复现；R626A 只提供当前 5416f 快照的重验结果。"
    )

    metrics_payload = {
        "design": scientific_design(),
        "coverage": coverage,
        "score_identity": score_identity,
        "price_snapshot": price_snapshot,
        "r578_published_reference": old_reference,
        "r625_audit_reference": r625_reference,
        "variants": variant_public,
        "variant_metrics": variant_metrics,
        "relative_metrics": primary_relative,
        "control_relative_metrics": control_relative,
        "vol14_relative_metrics": vol14_relative,
        "gate": gate,
        "admission_gates": admission_gates,
        "run_inventory": run_inventory,
        "r625_cross_check": r625_cross_check,
        "standard_validation": standard_validation,
        "standard_validation_check": validation_check,
    }
    gate_results = {
        "gate": gate,
        "admission_gates": admission_gates,
        "pass_count": passed_count,
        "fail_count": len(failed),
        "failed": failed,
        "all_pass": all_pass,
        "research_gate_conclusion": research_gate_conclusion,
        "r578_original_conclusion": old_reference["conclusion"],
        "r578_original_gate_pass": old_reference["gate_pass"],
        "r578_original_artifacts_modified": False,
        "gate_contract": RAW_R578_GATES,
        "gate_check_names": list(GATE_CHECK_NAMES),
        "run_inventory": run_inventory,
        "standard_validation_check": validation_check,
        "r625_cross_check": r625_cross_check,
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate_results,
        "metrics": metrics_payload,
        "source_result_hashes": [
            sha256(root / R578_RESULT.relative_to(ROOT)),
            sha256(root / R625_RESULT.relative_to(ROOT)),
        ],
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": dict(OUTPUT_POLICY),
    }
    envelope = ResearchResultEnvelope.model_validate(
        {
            **payload,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "formal_evidence": None,
        }
    )
    markdown = render_markdown(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=markdown,
        operation="r626a_r578_current_snapshot_revalidation_published",
    )
    payload["published"] = {
        "result_path": published.result_path.relative_to(ROOT).as_posix(),
        "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "ledger_record_id": published.ledger_record_id,
        "created": published.created,
    }
    return payload


def _render_gate_value(row: dict[str, Any], prefix: str) -> str:
    kind = row["value_kind"]
    value_key = "old_published_value" if prefix == "old" else "current_value"
    value = row[value_key]
    reference = row.get(prefix + "_reference_value")
    if kind == "pct":
        return _fmt_pct(value)
    if kind == "ratio":
        return _fmt_ratio(value)
    if kind == "beats":
        return f"{_fmt_pct(value)} vs {_fmt_pct(reference)} (Δ {_fmt_pct(float(value) - float(reference))})"
    return str(value)


def _render_gap(row: dict[str, Any]) -> str:
    if row["new_pass"]:
        return "—"
    if row.get("failure_gap"):
        return row["failure_gap"]
    return "fail"


def _render_variant_table(payload: dict[str, Any], variant: str) -> list[str]:
    lines = [
        f"### {variant}",
        "",
        "| 窗口 | 成本 | 年化收益 | 年化超额 HS300 | 超额 Sharpe | 下行 capture | 上行 capture | MDD | trades |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    vm = payload["metrics"]["variant_metrics"][variant]
    for window in ("full", "recent", "validation"):
        for cost, metric in vm[window].items():
            lines.append(
                "| {window} | {cost} | {ret} | {excess} | {sharpe} | {down} | {up} | {mdd} | {trades} |".format(
                    window=window,
                    cost=cost,
                    ret=_fmt_pct(metric.get("strategy_annual_return")),
                    excess=_fmt_pct(metric.get("excess_hs300_annual")),
                    sharpe=_fmt_ratio(metric.get("excess_sharpe")),
                    down=_fmt_ratio(metric.get("downside_capture")),
                    up=_fmt_ratio(metric.get("upside_capture")),
                    mdd=_fmt_pct(metric.get("max_drawdown")),
                    trades=metric.get("trade_count"),
                )
            )
    lines.append("")
    lines.append(
        "注：R578 原矩阵中 validation 仅 2x；conditional_vol14 仅 2x。未列出的窗口/成本组合不是本轮 run。"
    )
    lines.append("")
    return lines


def render_markdown(payload: dict[str, Any]) -> str:
    gate_results = payload["gate_results"]
    metrics = payload["metrics"]
    price = metrics["price_snapshot"]
    old = metrics["r578_published_reference"]
    r625 = metrics["r625_audit_reference"]
    lines: list[str] = [
        "# R626A R578 当前价格快照 14 条 admission gate 重验",
        "",
        "> research_type=`diagnostic_simulation`；纯历史 PIT 至 2026-11-05；不是新的 `project_formal` 准入证据；不产生 active version、订单、纸面目标或生产启用。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- 研究 gate 结论：`{gate_results['research_gate_conclusion']}`",
        f"- 14 条 gate：{gate_results['pass_count']}/14 通过，{gate_results['fail_count']} 条失败",
        f"- R578 原始发布结论：`{old['conclusion']}`（原字节与状态不改；本报告不追溯修改 R578）",
        "",
    ]
    if gate_results["failed"]:
        lines.append("- 失败条目：" + "、".join(f"`{name}`" for name in gate_results["failed"]))
    else:
        lines.append("- 失败条目：无；当前快照下 14 条全部通过。")
    lines.extend(
        [
            "",
            "## 价格树与输入绑定",
            "",
            f"- KLINE 完整树：`{price['kline_daily_enriched_full']['sha256']}`（{price['kline_daily_enriched_full']['partition_count']} 个分区，{price['kline_daily_enriched_full']['first_partition']} → {price['kline_daily_enriched_full']['last_partition']}）",
            f"- KLINE 窗口树（{price['kline_daily_enriched_window']['window_start']} → {price['kline_daily_enriched_window']['window_end']}）：`{price['kline_daily_enriched_window']['sha256']}`（{price['kline_daily_enriched_window']['partition_count']} 个分区，{price['kline_daily_enriched_window']['first_partition']} → {price['kline_daily_enriched_window']['last_partition']}）",
            f"- v3 extension timeseries 树：`{price['v3_timeseries']['sha256']}`",
            f"- membership：`{price['membership_sha256']}`",
            f"- industry：`{price['industry_sha256']}`",
            f"- 73-pair confirmed hash：`{price['confirmed_pairs_sha256']}`",
            f"- PIT 终点：`{price['pit_end']}`；price basis：{price['price_basis']}；universe：{price['universe_policy']}",
            "",
            "## R625 价格差异披露",
            "",
            (
                f"R625 在旧派生矩阵 vs 当前快照上测得：close 有效单元 {r625['close_both_valid_cells']} 个，"
                f"完全相等 {r625['close_exact_equal_cells']} 个（{float(r625['close_exact_equal_ratio']):.2%}），"
                f"微差 {r625['close_micro_diff_cells']} 个，max |Δ|={float(r625['close_max_abs_diff']):.8f}；"
                f"qfq 日收益 max |Δ|={float(r625['close_return_max_abs_diff']):.3e}；"
                f"R578 score canonical sha256=`{r625['score_canonical_sha256']}`（逐值一致）。"
            ),
            "",
            (
                "因此 R626A 不是复现旧价格快照，而是在当前 KLINE 5416f 快照上按 R578 原三 variant、"
                "原 17-run 矩阵重跑并逐条重验同一组 14 条 admission gate。"
            ),
            "",
            "## 运行矩阵",
            "",
            "| Variant | 窗口 | 成本 | runs |",
            "| --- | --- | --- | ---: |",
        ]
    )
    for variant in ("conditional_equal", "static_equal", "conditional_vol14"):
        for window, costs in payload["metrics"]["run_inventory"]["matrix"][variant].items():
            lines.append(f"| {variant} | {window} | {', '.join(costs)} | {len(costs)} |")
    lines.extend(
        [
            "",
            f"- 实际 run：`{payload['metrics']['run_inventory']['actual_total_runs']}`（R578.run_study 原 17-run 矩阵；不含 GBM）。",
            f"- formal evidence：`{'all saved / passed' if payload['metrics']['run_inventory']['formal_evidence_all_passed'] else 'INCOMPLETE'}`。",
            "",
            "## 三 variant 各窗口各成本结果",
            "",
        ]
    )
    for variant in ("conditional_equal", "static_equal", "conditional_vol14"):
        lines.extend(_render_variant_table(payload, variant))

    lines.extend(
        [
            "## 14 条 gate 新旧对照",
            "",
            "| Gate | 旧发布值 | 当前值 | 阈值 | 旧判定 | 新判定 | 差距 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in gate_results["admission_gates"]:
        lines.append(
            "| {gate} | {old} | {cur} | {threshold} | {oldpass} | {newpass} | {gap} |".format(
                gate=row["gate"],
                old=_render_gate_value(row, "old"),
                cur=_render_gate_value(row, "current"),
                threshold=row["threshold"],
                oldpass="true" if row["old_pass"] else "false",
                newpass="true" if row["new_pass"] else "false",
                gap=_render_gap(row),
            )
        )
    lines.extend(["", "## 失败条目与差距", ""])
    if gate_results["failed"]:
        for row in gate_results["admission_gates"]:
            if row["new_pass"]:
                continue
            lines.append(f"- `{row['gate']}`：{row.get('failure_gap') or '见 gate 明细'}（当前值 {row['current_value']} vs 阈值 {row['threshold']}）。")
    else:
        lines.append("- 无失败条目；14 条 gate 全部通过。")
    lines.extend(
        [
            "",
            "## 结论与边界",
            "",
            (
                "- 若本轮 14 条全部通过，研究 gate 结论为 `revalidated_on_current_snapshot`，最终结论仍为 "
                "`diagnostic_only`：这是当前快照上的重验，不是新的 `project_formal` 准入。"
                if gate_results["all_pass"]
                else "- 由于本轮存在失败条目，结论按预注册为 `rejected`；这不是对 R578 原发布字节的修改，而是说明其绝对水平 admission 无法在当前快照复现。"
            ),
            "- R578 原发布 `admitted_for_research`、preregistration/result/markdown 字节与历史状态保持不变；后续引用必须同时标注其 legacy pre-rematerialization 快照属性与 R626A 当前快照重验结果。",
            "- 5x 成本为 warning-only，非硬拒绝；2x 为基线，3x 为压力门槛。",
            "- 本报告不构成交易建议、策略准入、生产启用或前向 OOS 证据。",
            "",
            "## 已知限制",
            "",
        ]
    )
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines.extend(["", "## 负知识", ""])
    for item in payload["negative_knowledge"]:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## 复现",
            "",
            "```bash",
            "backend/.venv/bin/python scripts/research_r626a_r578_current_snapshot_revalidation.py --preflight",
            "backend/.venv/bin/python scripts/research_r626a_r578_current_snapshot_revalidation.py",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def preflight(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    outputs_exist = RESULT.exists() or MARKDOWN.exists()
    if not outputs_exist:
        return {
            "state": "frozen_unrun",
            "outputs_absent": True,
            "design": scientific_design(),
            "input_hashes": binding["input_hashes"],
            "expected_run_inventory": {
                "total_runs": EXPECTED_TOTAL_RUNS,
                "run_specs": [
                    {"variant": variant, "window": window, "cost": cost}
                    for variant, window, cost in _expected_run_specs()
                ],
            },
        }
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R626A result/markdown pair is incomplete")
    prereg_hash = verify_sidecar(PREREG)
    result_hash = verify_sidecar(RESULT)
    markdown_hash = verify_sidecar(MARKDOWN)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate(binding["preregistration"]),
        result,
        preregistration_sha256=prereg_hash,
    )
    if errors:
        raise RuntimeError(f"R626A result contract errors: {errors}")
    gate_results = result.gate_results
    if gate_results.get("all_pass") is not None:
        expected_conclusion = "diagnostic_only" if gate_results["all_pass"] else "rejected"
        if result.conclusion != expected_conclusion:
            raise RuntimeError(
                f"R626A conclusion/gate mismatch: {result.conclusion} vs {expected_conclusion}"
            )
    run_inventory = gate_results.get("run_inventory") or {}
    if run_inventory.get("actual_total_runs") != EXPECTED_TOTAL_RUNS:
        raise RuntimeError("R626A published run count mismatch")
    if not run_inventory.get("formal_evidence_all_passed"):
        raise RuntimeError("R626A published formal evidence incomplete")
    ledger = audit_research_bindings(
        DATA,
        [
            {
                "name": "r626a_r578_current_snapshot_revalidation",
                "operation": "r626a_r578_current_snapshot_revalidation_published",
                "research_id": RESEARCH_ID,
                "evidence_paths": [str(RESULT), str(MARKDOWN)],
            }
        ],
    )
    return {
        "state": "published",
        "outputs_absent": False,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "research_gate_conclusion": gate_results.get("research_gate_conclusion"),
        "pass_count": gate_results.get("pass_count"),
        "fail_count": gate_results.get("fail_count"),
        "failed": gate_results.get("failed"),
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def write_failure_attempt(error: Exception) -> Path | None:
    if RESULT.exists() or MARKDOWN.exists() or not PREREG.is_file():
        return None
    if ATTEMPT.exists() or ATTEMPT.with_name(ATTEMPT.name + ".sha256").exists():
        return None
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": RESEARCH_ID,
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "failed_stage": "runtime",
        "failure": f"{type(error).__name__}: {error}",
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": verify_sidecar(PREREG),
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "output_policy": dict(OUTPUT_POLICY),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(ATTEMPT, raw)
    return ATTEMPT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        pairs = R578.load_confirmed_pairs(ROOT)
        print(
            json.dumps(
                {
                    "design": scientific_design(),
                    "input_hashes": _input_hashes(ROOT),
                    "run_specs": [
                        {"variant": variant, "window": window, "cost": cost}
                        for variant, window, cost in _expected_run_specs()
                    ],
                    "pair_count": len(pairs),
                    "pair_hash": R578.confirmed_pair_hash(pairs),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists() or RESULT.with_name(RESULT.name + ".sha256").exists():
        raise FileExistsError("R626A result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except Exception as error:
        attempt = write_failure_attempt(error)
        if attempt is not None:
            print(f"R626A failure attempt written: {attempt.relative_to(ROOT).as_posix()}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "pass_count": payload["gate_results"]["pass_count"],
                "fail_count": payload["gate_results"]["fail_count"],
                "failed": payload["gate_results"]["failed"],
                "run_inventory": payload["metrics"]["run_inventory"]["actual_total_runs"],
                "score_identity": payload["metrics"]["score_identity"],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
