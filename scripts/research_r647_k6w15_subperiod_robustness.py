#!/usr/bin/env python3
"""R647: R645 选中变体 K6/w1.5 冻结曲线的子时段稳健性与时间集中度归因。

本 runner 只读取 R645/R646/R630 已冻结结果与冻结回测 manifest。schema_version=1
manifest 不持久化逐日 equity_curve，因此曲线必须在内存中由冻结 config 与
R645 prepared matrix 确定性重建，并逐条与 result 中冻结的 curve_sha256 核对。
不调用 run_with_evidence，不新增 run_id，不选参，不重新晋升。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.factor_research.automation import audit_research_bindings  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)


RESEARCH_TYPE = "attribution"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r647_k6w15_subperiod_robustness_preregistration.json"
)


# ---------------------------------------------------------------------------
# 路径、常量与输入绑定
# ---------------------------------------------------------------------------


def _paths() -> dict[str, Path]:
    root = _project_root()
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r647_k6w15_subperiod_robustness_result.json",
        "markdown": research / "r647_k6w15_subperiod_robustness_result.md",
        "attempt": research / "r647_attempt1_failure.json",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_runner": root / "scripts" / "research_r645_ep_injection_boundary.py",
        "r646_result": research / "r646_bk6_subperiod_robustness_result.json",
        "r646_prereg": research / "r646_bk6_subperiod_robustness_preregistration.json",
        "r646_runner": root / "scripts" / "research_r646_bk6_subperiod_robustness.py",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_runner": root / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "kline": root / "data" / "kline_daily_enriched",
        "kline_index_daily": root / "data" / "kline_index_daily",
        "kline_index_enriched": root / "data" / "kline_index_enriched",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
    }


def _constants() -> dict[str, Any]:
    return {
        "research_id": "R647",
        "runner": "scripts/research_r647_k6w15_subperiod_robustness.py",
        "source_research_id": "R645",
        "reference_research_id": "R646",
        "control_research_id": "R630",
        "benchmark": "000300.SH",
        "windows": {
            "full": (date(2022, 5, 5), date(2026, 11, 5)),
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "validation_months": [f"2025-{month:02d}" for month in range(1, 11)],
        "validation_subperiods": {
            "2025Q1": (date(2025, 1, 1), date(2025, 3, 31)),
            "2025Q2": (date(2025, 4, 1), date(2025, 6, 30)),
            "2025Q3": (date(2025, 7, 1), date(2025, 9, 30)),
            "2025Q4_to_cutoff": (date(2025, 10, 1), date(2025, 10, 13)),
        },
        "years": {
            "2022": (date(2022, 5, 5), date(2022, 12, 31)),
            "2023": (date(2023, 1, 1), date(2023, 12, 31)),
            "2024": (date(2024, 1, 1), date(2024, 12, 31)),
            "2025": (date(2025, 1, 1), date(2025, 12, 31)),
            "2026YTD": (date(2026, 1, 1), date(2026, 11, 5)),
        },
        "variants": {
            "static_equal": {
                "display": "R630 static_equal",
                "source": "r630",
                "source_variant": "static_equal",
                "score_field": "core_score",
            },
            "conditional_equal": {
                "display": "R630 conditional_equal",
                "source": "r630",
                "source_variant": "conditional_equal",
                "score_field": "score",
            },
            "k6w15": {
                "display": "R645 K6/w1.5",
                "source": "r645",
                "source_variant": "conditional_state_ep_b_k6_w1p5",
                "score_field": "r645_conditional_state_ep_b_k6_w1p5_score",
            },
        },
        "primary_variant": "k6w15",
        "reference_variant": "conditional_state_ep_b_k6",
        "reference_label": "R644 B_K6 (audited by R646)",
        "cost": "2x",
        "nw_lag": 20,
        "rolling_window": 252,
        "rolling_min_count": 800,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        # 沿用 R646 的 seed，保证 validation 曲线相同时 bootstrap 与 R646 可逐位复核。
        "bootstrap_seed": 64620261208,
        "bootstrap_threshold_annual": -0.02,
        "expected_validation_months": 10,
        "expected_validation_observations": 185,
        "expected_full_observations": 1092,
        "monthly_positive_min": 6,
        "subperiod_positive_min": 3,
        "bootstrap_positive_prob_min": 0.90,
        "top2_positive_share_max": 0.80,
        "curve_count": 12,
        "expected_r645_manifest_count": 90,
        "expected_r630_manifest_count": 18,
        "expected_r646_curve_run_count": 12,
        "expected_source_hashes": {
            "r645_result_sha256": "baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e",
            "r645_preregistration_sha256": "9145f85797fe073c113165388b9700af0165585cd091012be5e7a013bbbb16fc",
            "r645_runner_sha256": "8b18d2137de9259e187152057610b0656c307c46ea3c06c3c578a04cc8b22d81",
            "r646_result_sha256": "aa82e6ee408931d9bb568c01721cb1764c2f156226339438acd8d7bec5d9704d",
            "r646_preregistration_sha256": "40a429c28d8e6eb94c17cd7c0697847b263e91096ca00b59f94c8a98d327fe4d",
            "r646_runner_sha256": "bd823e8a87f9f5f9f156784a49c60ae81f33facd1ed690d7635bf09acd1ae376",
            "r630_result_sha256": "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b",
            "r630_preregistration_sha256": "2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da",
            "r630_runner_sha256": "f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e",
        },
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    if temporary.exists():
        temporary.unlink()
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


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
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


@lru_cache(maxsize=None)
def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=None)
def _r645() -> Any:
    return _load_module("research_r645_ep_injection_boundary")


@lru_cache(maxsize=None)
def _r646() -> Any:
    return _load_module("research_r646_bk6_subperiod_robustness")


@lru_cache(maxsize=None)
def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


def _row_from_result(
    result: dict[str, Any], *, source: str, variant_key: str, window: str
) -> dict[str, Any]:
    constants = _constants()
    source_variant = constants["variants"][variant_key]["source_variant"]
    variant = result["metrics"]["variants"][source_variant][window][constants["cost"]]
    manifests = [
        row
        for row in result["metrics"]["run_manifests"]
        if row["variant"] == source_variant
        and row["window"] == window
        and row["cost"] == constants["cost"]
    ]
    if len(manifests) != 1:
        raise RuntimeError(f"R647 manifest row missing: {source}|{variant_key}|{window}")
    manifest = manifests[0]
    curve_sha = (variant.get("metrics") or {}).get("comparison", {}).get("curve_sha256")
    if not isinstance(curve_sha, str):
        raise RuntimeError(f"R647 curve hash missing: {source}|{variant_key}|{window}")
    return {
        "source": source,
        "source_variant": source_variant,
        "variant": variant_key,
        "window": window,
        "run_id": str(variant["run_id"]),
        "manifest_path": str(manifest["manifest_path"]),
        "manifest_sha256": str(manifest["manifest_sha256"]),
        "curve_sha256": curve_sha,
        "stats": dict(variant.get("stats") or {}),
        "trade_count": variant.get("trade_count"),
        "start": str(variant.get("start")),
        "end": str(variant.get("end")),
        "metrics": dict(variant.get("metrics") or {}),
    }


def _source_rows(results: dict[str, Any]) -> dict[str, dict[str, Any]]:
    constants = _constants()
    rows: dict[str, dict[str, Any]] = {}
    for variant_key, spec in constants["variants"].items():
        result = results[spec["source"]]
        for window in constants["windows"]:
            key = f"{variant_key}|{window}"
            rows[key] = _row_from_result(
                result,
                source=spec["source"],
                variant_key=variant_key,
                window=window,
            )
    if len(rows) != constants["curve_count"]:
        raise RuntimeError(f"R647 expected 12 source rows, got {len(rows)}")
    return rows


@lru_cache(maxsize=None)
def _load_source() -> dict[str, Any]:
    paths = _paths()
    constants = _constants()
    actual_hashes = {
        "r645_result_sha256": verify_sidecar(paths["r645_result"]),
        "r645_preregistration_sha256": verify_sidecar(paths["r645_prereg"]),
        "r645_runner_sha256": sha256(paths["r645_runner"]),
        "r646_result_sha256": verify_sidecar(paths["r646_result"]),
        "r646_preregistration_sha256": verify_sidecar(paths["r646_prereg"]),
        "r646_runner_sha256": sha256(paths["r646_runner"]),
        "r630_result_sha256": verify_sidecar(paths["r630_result"]),
        "r630_preregistration_sha256": verify_sidecar(paths["r630_prereg"]),
        "r630_runner_sha256": sha256(paths["r630_runner"]),
    }
    for key, expected in constants["expected_source_hashes"].items():
        if actual_hashes[key] != expected:
            raise RuntimeError(f"R647 source hash mismatch: {key}")
    r645 = json.loads(paths["r645_result"].read_text(encoding="utf-8"))
    r646 = json.loads(paths["r646_result"].read_text(encoding="utf-8"))
    r630 = json.loads(paths["r630_result"].read_text(encoding="utf-8"))
    if (
        r645.get("research_id") != "R645"
        or r646.get("research_id") != "R646"
        or r630.get("research_id") != "R630"
    ):
        raise RuntimeError("R647 source identity mismatch")
    if r645.get("research_type") != "diagnostic_simulation":
        raise RuntimeError("R647 R645 research type changed")
    if r646.get("research_type") != "attribution":
        raise RuntimeError("R647 R646 research type changed")
    if r630.get("research_type") not in {"statistical_screen", "diagnostic_simulation"}:
        raise RuntimeError("R647 R630 research type changed")
    if r646.get("gate_results", {}).get("pass") is not True:
        raise RuntimeError("R647 R646 audit gate did not pass")
    selected = (r645.get("metrics", {}).get("selection") or {}).get("selected_variant")
    if selected != "conditional_state_ep_b_k6_w1p5":
        raise RuntimeError(f"R647 R645 selected variant changed: {selected}")
    rows = _source_rows({"r645": r645, "r630": r630})
    manifests: dict[str, dict[str, Any]] = {}
    all_manifest_hashes: dict[str, str] = {}
    # R645 全部 90 条 manifest 完整性核对；同时保留 K6/w1.5 的 9 条 cost ladder。
    r645_manifests = r645["metrics"].get("run_manifests") or []
    if len(r645_manifests) != constants["expected_r645_manifest_count"]:
        raise RuntimeError(f"R647 R645 manifest count changed: {len(r645_manifests)}")
    k6w15_manifest_rows: list[dict[str, Any]] = []
    for row in r645_manifests:
        label = f"r645_{row['variant']}_{row['window']}_{row['cost']}"
        manifest_path = paths["data"] / str(row["manifest_path"])
        digest = sha256(manifest_path)
        if digest != row["manifest_sha256"]:
            raise RuntimeError(f"R647 R645 manifest hash mismatch: {label}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != row["run_id"]:
            raise RuntimeError(f"R647 R645 manifest run_id mismatch: {label}")
        all_manifest_hashes[f"{label}_sha256"] = digest
        if row["variant"] == "conditional_state_ep_b_k6_w1p5":
            k6w15_manifest_rows.append(dict(row))
    if len(k6w15_manifest_rows) != 9:
        raise RuntimeError(f"R647 K6/w1.5 manifest ladder changed: {len(k6w15_manifest_rows)}")
    r630_manifests = r630["metrics"].get("run_manifests") or []
    if len(r630_manifests) != constants["expected_r630_manifest_count"]:
        raise RuntimeError(f"R647 R630 manifest count changed: {len(r630_manifests)}")
    for row in r630_manifests:
        label = f"r630_{row['variant']}_{row['window']}_{row['cost']}"
        manifest_path = paths["data"] / str(row["manifest_path"])
        digest = sha256(manifest_path)
        if digest != row["manifest_sha256"]:
            raise RuntimeError(f"R647 R630 manifest hash mismatch: {label}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != row["run_id"]:
            raise RuntimeError(f"R647 R630 manifest run_id mismatch: {label}")
        all_manifest_hashes[f"{label}_sha256"] = digest
    # R646 自身不持久化 run_manifests，只在 curve_recovery.runs 中记录 12 条引用。
    r646_runs = (r646["metrics"].get("curve_recovery") or {}).get("runs") or []
    if len(r646_runs) != constants["expected_r646_curve_run_count"]:
        raise RuntimeError(f"R647 R646 curve run count changed: {len(r646_runs)}")
    r646_curve_runs: dict[str, dict[str, Any]] = {}
    for row in r646_runs:
        label = f"r646_{row['variant']}_{row['window']}"
        manifest_path = paths["data"] / "backtest_runs" / f"{row['run_id']}.json"
        digest = sha256(manifest_path)
        if digest != row["manifest_sha256"]:
            raise RuntimeError(f"R647 R646 referenced manifest hash mismatch: {label}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != row["run_id"]:
            raise RuntimeError(f"R647 R646 referenced manifest run_id mismatch: {label}")
        all_manifest_hashes[f"{label}_sha256"] = digest
        r646_curve_runs[f"{row['variant']}|{row['window']}"] = dict(row)
    for key, row in rows.items():
        manifest_path = paths["data"] / row["manifest_path"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        summary = manifest.get("result_summary") or {}
        expected = row.get("stats") or {}
        for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "n_trades"):
            if field not in summary:
                raise RuntimeError(f"R647 manifest summary missing {field}: {key}")
            tolerance = 5e-3 if field == "sharpe" else 1e-4
            if abs(float(summary[field]) - float(expected.get(field) or 0.0)) > tolerance:
                raise RuntimeError(f"R647 manifest summary mismatch: {key}|{field}")
        manifests[key] = {
            "path": row["manifest_path"],
            "sha256": row["manifest_sha256"],
            "run_id": row["run_id"],
            "result_summary": summary,
        }
    prepared = r645["metrics"].get("prepared_matrix_binding") or {}
    score_binding = r645["metrics"].get("score_binding") or {}
    if set(prepared) != set(constants["windows"]) or set(score_binding) != set(constants["windows"]):
        raise RuntimeError("R647 R645 prepared/score binding incomplete")
    reference_validation = r646_curve_runs.get("bk6|validation")
    if reference_validation is None:
        raise RuntimeError("R647 R646 B_K6 validation curve reference missing")
    k6w15_validation = rows["k6w15|validation"]
    validation_curve_identity = (
        k6w15_validation["curve_sha256"] == reference_validation["expected_curve_sha256"]
    )
    if not validation_curve_identity:
        raise RuntimeError("R647 R645 K6/w1.5 validation curve is not identical to R646 B_K6")
    return {
        "r645": r645,
        "r646": r646,
        "r630": r630,
        "r645_manifest_hash_count": len([key for key in all_manifest_hashes if key.startswith("r645_")]),
        "r630_manifest_hash_count": len([key for key in all_manifest_hashes if key.startswith("r630_")]),
        "r646_manifest_hash_count": len([key for key in all_manifest_hashes if key.startswith("r646_")]),
        "rows": rows,
        "manifests": manifests,
        "all_manifest_hashes": all_manifest_hashes,
        "k6w15_manifest_rows": sorted(
            k6w15_manifest_rows,
            key=lambda row: (row["window"], row["cost"]),
        ),
        "r646_curve_runs": r646_curve_runs,
        "hashes": actual_hashes,
        "prepared_matrix_binding_sha256": _canonical_sha256(prepared),
        "score_binding_sha256": _canonical_sha256(score_binding),
        "validation_curve_identity": validation_curve_identity,
        "reference_validation_curve_sha256": reference_validation["expected_curve_sha256"],
    }


def _input_hashes() -> dict[str, str]:
    paths = _paths()
    source = _load_source()
    hashes = dict(source["hashes"])
    hashes.update(source["all_manifest_hashes"])
    for key, row in source["rows"].items():
        safe = key.replace("|", "_")
        hashes[f"{safe}_manifest_sha256"] = row["manifest_sha256"]
        hashes[f"{safe}_curve_sha256"] = row["curve_sha256"]
    for row in source["k6w15_manifest_rows"]:
        safe = f"k6w15_{row['window']}_{row['cost']}"
        hashes[f"{safe}_manifest_sha256"] = row["manifest_sha256"]
    for key, row in source["r646_curve_runs"].items():
        safe = key.replace("|", "_")
        hashes[f"r646_{safe}_curve_sha256"] = row["expected_curve_sha256"]
        hashes[f"r646_{safe}_manifest_sha256"] = row["manifest_sha256"]
    hashes["r645_prepared_matrix_binding_sha256"] = source["prepared_matrix_binding_sha256"]
    hashes["r645_score_binding_sha256"] = source["score_binding_sha256"]
    hashes["kline_daily_enriched_full_sha256"] = _tree_hash(paths["kline"])["sha256"]
    hashes["industry_history_sha256"] = sha256(paths["industry"])
    hashes["hs300_index_daily_full_sha256"] = _tree_hash(paths["kline_index_daily"])["sha256"]
    hashes["hs300_index_enriched_full_sha256"] = _tree_hash(paths["kline_index_enriched"])["sha256"]
    return hashes


# ---------------------------------------------------------------------------
# 预注册文档
# ---------------------------------------------------------------------------


def _output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R647 仅对冻结 R645 K6/w1.5 曲线做子时段与 bootstrap 归因，不产生合成市场压力结论。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "候选、窗口、成本、子时段、滚动窗口与 bootstrap 配置均已冻结，无参数搜索或选参。",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R647 是 attribution / derived_analysis_only，不是 project_formal、策略准入或前向 OOS。",
        "所有分析只读取 R645/R646/R630 冻结结果；曲线由冻结 config 与 R645 prepared matrix 在内存中重建，不调用 run_with_evidence，不新增 backtest run_id。",
        "R645/R630 使用固定当前 HS300 成分池，存在幸存者偏差；子时段切片均来自同一历史样本，不是独立样本。",
        "R645 BH q=8.99293e-05 来自 train 2x 日超额 Newey-West 单侧检验并经 10 点 BH 校正；它不是 validation 时间稳健性检验，不能替代本归因的预注册门槛。",
        "R645 K6/w1.5 与 R644 B_K6 的 validation 2x 曲线 canonical SHA-256 相同；因此 validation 逐月、子时段与 bootstrap 结果必然相同，full/train/recent 更强不改变 validation 时间集中结论。",
        "validation 的 2025Q4_to_cutoff 只含 2025-10-01..2025-10-13，权重低于完整季度。",
        "滚动 252 日分布使用 R554 同口径的交易日复利策略收益减 HS300 收益，不声称可交易实现。",
        "月度、季度、年度与 bootstrap 数字均依赖冻结曲线和 HS300 指数日线；指数或成分数据修订会使输入哈希失配。",
        "不产生 active 版本、订单、纸面目标、网络采集、定时任务或生产启用。",
    ]


def _design() -> dict[str, Any]:
    constants = _constants()
    return {
        "question": "R645 选中变体 K6/w1.5 的 validation 转正是否稳健分布于各子时段，还是与 R646 审计的 B_K6 一样属于时间集中？",
        "hypothesis": "若 K6/w1.5 与 B_K6 的 validation 曲线逐位相同，则其月度、季度与 bootstrap 稳健性结论必须与 R646 完全一致（R646 已判 time_concentrated）；full/train/recent 的更强数字不改变 validation 时间分布结论。若曲线不同，则按同一 R646 口径量化差异并独立分级。",
        "source_research_ids": ["R645", "R646", "R630"],
        "primary_variant": constants["primary_variant"],
        "reference_variant": constants["reference_variant"],
        "control_variants": ["static_equal", "conditional_equal"],
        "method": "从 R645/R630 冻结 2x manifest 与 R645 prepared matrix 确定性重建 3 variants × 4 windows = 12 条曲线，先逐条核对 curve_sha256，再按 R646 完全相同口径计算月度、validation 季度、完整窗口逐年、滚动 252 日与 validation 日超额 moving-block bootstrap；同时将 K6/w1.5 validation 曲线、派生表与 bootstrap 同 R646 的 B_K6 审计结果逐项对照。",
        "windows": {key: {"start": str(value[0]), "end": str(value[1])} for key, value in constants["windows"].items()},
        "variant_mapping": {
            "static_equal": {"source": "R630", "source_variant": "static_equal", "score_field": "core_score"},
            "conditional_equal": {"source": "R630", "source_variant": "conditional_equal", "score_field": "score"},
            "k6w15": {
                "source": "R645",
                "source_variant": "conditional_state_ep_b_k6_w1p5",
                "score_field": "r645_conditional_state_ep_b_k6_w1p5_score",
            },
        },
        "validation_months": [f"2025-{month:02d}" for month in range(1, 11)],
        "validation_subperiods": {key: {"start": str(value[0]), "end": str(value[1])} for key, value in constants["validation_subperiods"].items()},
        "subperiod_partition": "validation 按自然季度切为 2025Q1/Q2/Q3 与 2025Q4_to_cutoff；四段连续、不重叠并精确覆盖 2025-01-01..2025-10-13。该口径与 R646 完全相同。",
        "years": {key: {"start": str(value[0]), "end": str(value[1])} for key, value in constants["years"].items()},
        "monthly_metric": "月末权益相对上月末权益的策略收益减同一区间 HS300 收益；区间按实际交易日复利。",
        "subperiod_metric": "子段末权益相对子段开始前权益的策略收益减同一区间 HS300 收益。",
        "yearly_metric": "自然年（首尾不足年取冻结窗口边界）的策略复利收益减 HS300 复利收益。",
        "rolling_metric": "R554 同口径滚动 252 个交易日：策略复利收益减 HS300 复利收益；报告 p05/p50/p95 与正值比例。",
        "bootstrap": {
            "method": "moving_block_bootstrap_daily_excess_mean",
            "window": "validation",
            "block_size": constants["bootstrap_block"],
            "paths": constants["bootstrap_paths"],
            "seed": constants["bootstrap_seed"],
            "sampling": "circular moving blocks over aligned validation daily K6/w1.5 excess returns, preserving source length.",
            "statistic": "252 * bootstrap path mean daily excess; annualized arithmetic mean excess.",
            "confidence_interval": [0.025, 0.975],
            "thresholds": [0.0, constants["bootstrap_threshold_annual"]],
        },
        "concentration": {
            "monthly_positive_share": "max(monthly excess, 0) / sum of all positive monthly excess values",
            "top2_positive_share": "sum of the two largest positive monthly excess values / sum of all positive monthly excess values",
            "hhi_positive": "sum of squared positive monthly excess shares",
            "hhi_positive_normalized": "(HHI - 1/n_months) / (1 - 1/n_months)",
        },
        "validation_identity_test": {
            "reference": constants["reference_label"],
            "test": "R645 K6/w1.5 validation 2x canonical curve_sha256 与 R646 curve_recovery 中 B_K6 validation 2x curve_sha256 完全相等；并逐项对照月度、子时段与 bootstrap 输出。",
            "expected_if_identical": "validation 稳健性结论与 R646 一致（time_concentrated），不因 full/train 更强而改变。",
        },
        "classification_rule": {
            "robust": f"monthly positive count >= {constants['monthly_positive_min']}/10 AND validation subperiod positive count >= {constants['subperiod_positive_min']}/4 AND bootstrap P(mean>0) >= {constants['bootstrap_positive_prob_min']:.2f} AND top2 positive share < {constants['top2_positive_share_max']:.2f}.",
            "time_concentrated": "otherwise; requires focused forward OOS before interpreting the validation sign as durable.",
            "forward_oos_requirement": "若分级为 time_concentrated，前向 OOS 必须覆盖新的 2025-08/09 同类情景及至少四个连续季度，并预先冻结唯一候选与统计口径。",
        },
        "statistics": {
            "newey_west_lag": constants["nw_lag"],
            "bh_q_disclosure": 8.99293e-05,
            "bh_p_disclosure": 2.96727e-05,
            "bh_q_threshold": 0.20,
            "bh_statistic_window": "R645 train 2x daily excess vs HS300; family size 10; not validation",
            "bootstrap_block": constants["bootstrap_block"],
            "bootstrap_paths": constants["bootstrap_paths"],
            "bootstrap_seed": constants["bootstrap_seed"],
        },
        "standard_validation": _standard_validation_declaration(),
    }


def _gates() -> dict[str, Any]:
    constants = _constants()
    return {
        "source_hashes_verified": True,
        "curve_reconstruction_required": True,
        "expected_curve_count": constants["curve_count"],
        "expected_r645_manifests": constants["expected_r645_manifest_count"],
        "expected_r630_manifests": constants["expected_r630_manifest_count"],
        "expected_r646_curve_runs": constants["expected_r646_curve_run_count"],
        "expected_validation_months": constants["expected_validation_months"],
        "expected_validation_subperiods": 4,
        "expected_years": 5,
        "rolling_window": constants["rolling_window"],
        "rolling_min_count": constants["rolling_min_count"],
        "bootstrap_block": constants["bootstrap_block"],
        "bootstrap_paths": constants["bootstrap_paths"],
        "validation_curve_identity_required": True,
        "manifest_counts_unchanged": True,
        "diagnostic_only": True,
        "known_limits": _known_limits(),
    }


def _falsification_checks() -> list[str]:
    return [
        "12/12 重建曲线的 canonical SHA-256 与冻结 result curve_sha256 完全一致",
        "R645 全部 90 条、R630 全部 18 条 manifest 文件哈希和 run_id 均与冻结 result 一致",
        "R646 引用的 12 条曲线 manifest 文件哈希与 run_id 均与其 curve_recovery 一致",
        "R645 K6/w1.5 validation 2x curve_sha256 与 R646 B_K6 validation 2x curve_sha256 完全相同",
        "K6/w1.5 validation 月度、四个季度与 bootstrap 输出同 R646 B_K6 审计结果逐项一致",
        "validation 月度表完整覆盖 2025-01..2025-10",
        "full 逐年表覆盖 2022/2023/2024/2025/2026YTD",
        "rolling 252 日统计与 R645/R630 冻结 rolling_252d 指标在容差内一致",
        "bootstrap 使用 block=20、paths=2000、与 R646 相同 seed，且只重采样 validation 冻结日超额",
        "运行前后 backtest manifest 数量不变，没有新增 run_id",
        "结论仅为稳健或时间集中，不产生可晋升版本、订单或生产启用",
    ]


def freeze_preregistration(root: Path | None = None) -> Path:
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(paths["prereg"])
    payload = {
        "schema_version": 1,
        "research_id": _constants()["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": _design()["question"],
        "hypothesis": _design()["hypothesis"],
        "study_scope": "research_only",
        "runner": _constants()["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r645_r646_r630",
        "input_hashes": _input_hashes(),
        "parameters": _design(),
        "sample": {
            "windows": _design()["windows"],
            "source_result": str(paths["r645_result"].relative_to(paths["root"])),
            "source_preregistration": str(paths["r645_prereg"].relative_to(paths["root"])),
            "reference_result": str(paths["r646_result"].relative_to(paths["root"])),
            "reference_preregistration": str(paths["r646_prereg"].relative_to(paths["root"])),
            "control_result": str(paths["r630_result"].relative_to(paths["root"])),
            "benchmark": _constants()["benchmark"],
            "data_cutoff": "2026-11-05",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": _gates(),
        "falsification_checks": _falsification_checks(),
        "output_policy": _output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding() -> dict[str, Any]:
    paths = _paths()
    prereg_sha = verify_sidecar(paths["prereg"])
    prereg = json.loads(paths["prereg"].read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R647 runner hash no longer matches preregistration")
    current_hashes = _input_hashes()
    if prereg["input_hashes"] != current_hashes:
        missing = sorted(set(prereg["input_hashes"]) - set(current_hashes))
        extra = sorted(set(current_hashes) - set(prereg["input_hashes"]))
        changed = sorted(
            key
            for key in set(prereg["input_hashes"]) & set(current_hashes)
            if prereg["input_hashes"][key] != current_hashes[key]
        )
        raise RuntimeError(f"R647 input changed: missing={missing} extra={extra} changed={changed}")
    if prereg["parameters"] != _design():
        raise RuntimeError("R647 design changed after freeze")
    return {"preregistration_sha256": prereg_sha, "prereg": prereg, "source": _load_source()}


# ---------------------------------------------------------------------------
# 冻结曲线重建
# ---------------------------------------------------------------------------


def _load_prepared(source: dict[str, Any] | None = None) -> dict[str, Any]:
    prepared = _r645()._load_fixed_panel_and_prepared(_project_root())
    source = source or _load_source()
    if _canonical_sha256(prepared["prepared_matrix"]) != source["prepared_matrix_binding_sha256"]:
        raise RuntimeError("R647 R645 prepared matrix binding changed")
    if _canonical_sha256(prepared["score_binding"]) != source["score_binding_sha256"]:
        raise RuntimeError("R647 R645 score binding changed")
    return prepared


def _stats_match(run: dict[str, Any], row: dict[str, Any]) -> bool:
    expected = row.get("stats") or {}
    actual = run.get("stats") or {}
    for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "n_trades"):
        left = float(actual.get(field) or 0.0)
        right = float(expected.get(field) or 0.0)
        tolerance = 5e-3 if field == "sharpe" else 1e-4
        if abs(left - right) > tolerance:
            return False
    return True


def _replay_run(
    prepared: dict[str, Any], *, variant: str, window: str
) -> dict[str, Any]:
    constants = _constants()
    r533 = _load_module("research_r533_core_formal_portfolio")
    start, end = constants["windows"][window]
    prepared_window = prepared["prepared_by_window"][window]
    p5 = prepared["p5"]
    service = prepared["service"]
    config = r533.build_formal_config(
        p5,
        prepared_window,
        start=start,
        end=end,
        max_positions=10,
        max_hold_days=60,
        cost_label=constants["cost"],
        score_field=constants["variants"][variant]["score_field"],
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": prepared["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    from app.backtest.strategy import BacktestResultPolicy

    result = service.run(
        config,
        prepared=prepared_window,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R647 replay error {variant}|{window}: {result.error}")
    curve = list(result.equity_curve)
    curve_sha = hashlib.sha256(_canonical(curve)).hexdigest()
    return {
        "variant": variant,
        "window": window,
        "curve": curve,
        "trades": [dict(trade) for trade in result.trades],
        "stats": dict(result.stats),
        "reconstructed_curve_sha256": curve_sha,
        "curve_points": len(curve),
    }


def _replay_all(
    prepared: dict[str, Any], source: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    constants = _constants()
    output: dict[str, dict[str, Any]] = {}
    for variant in constants["variants"]:
        for window in constants["windows"]:
            key = f"{variant}|{window}"
            print(f"R647: replay {key}", flush=True)
            run = _replay_run(prepared, variant=variant, window=window)
            row = source["rows"][key]
            if run["reconstructed_curve_sha256"] != row["curve_sha256"]:
                raise RuntimeError(
                    "R647 curve hash mismatch "
                    f"{key}: {run['reconstructed_curve_sha256']} != {row['curve_sha256']}"
                )
            if not _stats_match(run, row):
                raise RuntimeError(f"R647 replayed stats mismatch: {key}")
            run["run_id"] = row["run_id"]
            run["expected_manifest_sha256"] = row["manifest_sha256"]
            run["expected_curve_sha256"] = row["curve_sha256"]
            output[key] = run
    if len(output) != constants["curve_count"]:
        raise RuntimeError("R647 replay count changed")
    return output


# ---------------------------------------------------------------------------
# 日序列、月度、子时段、年度、滚动与 bootstrap
# ---------------------------------------------------------------------------


def _index_returns(service: Any) -> dict[str, float]:
    constants = _constants()
    start = constants["windows"]["full"][0]
    end = constants["windows"]["full"][1]
    frame = service.engine.repo.get_index_daily(
        constants["benchmark"],
        start,
        end,
        columns=["date", "close"],
    )
    import polars as pl

    frame = frame.filter(pl.col("close").is_not_null() & (pl.col("close") > 0)).sort("date")
    dates = [str(value)[:10] for value in frame["date"].to_list()]
    closes = [float(value) for value in frame["close"].to_list()]
    if len(dates) < 1000:
        raise RuntimeError("R647 HS300 index series too short")
    return {
        dates[index]: closes[index] / closes[index - 1] - 1.0
        for index in range(1, len(dates))
    }


def _curve_returns(curve: list[dict[str, Any]]) -> dict[str, float]:
    output: dict[str, float] = {}
    for index in range(1, len(curve)):
        previous = float(curve[index - 1]["value"])
        current = float(curve[index]["value"])
        if previous > 0.0:
            output[str(curve[index]["date"])[:10]] = current / previous - 1.0
    return output


def _compound(values: list[float]) -> float:
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return result - 1.0


def _period_return(returns: dict[str, float], start: date, end: date) -> float:
    start_text = str(start)
    end_text = str(end)
    return _compound(
        [returns[day] for day in sorted(returns) if start_text < day <= end_text]
    )


def _aligned_series(
    curve: list[dict[str, Any]],
    start: date,
    end: date,
    index_returns: dict[str, float],
) -> dict[str, Any]:
    strategy = _curve_returns(curve)
    start_text = str(start)
    end_text = str(end)
    days = [
        day
        for day in sorted(strategy)
        if start_text < day <= end_text and day in index_returns
    ]
    missing = [
        day
        for day in sorted(strategy)
        if start_text < day <= end_text and day not in index_returns
    ]
    if missing:
        raise RuntimeError(f"R647 strategy days missing HS300 returns: {missing[:3]}")
    if not days:
        raise RuntimeError("R647 empty aligned return series")
    strategy_values = np.asarray([strategy[day] for day in days], dtype=np.float64)
    index_values = np.asarray([index_returns[day] for day in days], dtype=np.float64)
    return {
        "days": days,
        "strategy_returns": strategy,
        "strategy": strategy_values,
        "index": index_values,
        "excess": strategy_values - index_values,
    }


def _window_period(
    run: dict[str, Any], window: str, index_returns: dict[str, float]
) -> dict[str, Any]:
    start, end = _constants()["windows"][window]
    strategy_returns = _curve_returns(run["curve"])
    strategy = _period_return(strategy_returns, start, end)
    benchmark = _period_return(index_returns, start, end)
    aligned = _aligned_series(run["curve"], start, end, index_returns)
    source_metrics = (
        _load_source()["rows"][f"{run['variant']}|{window}"].get("metrics") or {}
    )
    comparison = source_metrics.get("comparison") or {}
    observations = len(aligned["days"])
    excess = strategy - benchmark
    annualized_excess = (
        (1.0 + excess) ** (252.0 / observations) - 1.0
        if excess > -1.0 and observations > 0
        else None
    )
    checks = {
        "strategy_return": abs(strategy - float(comparison.get("strategy_return") or 0.0)) <= 2e-4,
        "hs300_return": abs(benchmark - float(comparison.get("hs300_return") or 0.0)) <= 2e-8,
        "excess_hs300": abs(excess - float(comparison.get("excess_hs300") or 0.0)) <= 2e-4,
        "excess_hs300_annual": (
            annualized_excess is not None
            and abs(annualized_excess - float(source_metrics.get("excess_hs300_annual") or 0.0)) <= 1e-4
        ),
    }
    if not all(checks.values()):
        raise RuntimeError(
            f"R647 frozen period metric mismatch: {run['variant']}|{window}: {checks}"
        )
    return {
        "variant": run["variant"],
        "window": window,
        "observations": observations,
        "strategy_return": round(strategy, 10),
        "hs300_return": round(benchmark, 10),
        "excess": round(excess, 10),
        "excess_hs300_annual": round(annualized_excess, 10) if annualized_excess is not None else None,
        "mean_daily_excess": round(float(aligned["excess"].mean()), 12),
        "source_checks": checks,
    }


def _monthly_rows(
    run: dict[str, Any], index_returns: dict[str, float]
) -> list[dict[str, Any]]:
    constants = _constants()
    start, end = constants["windows"]["validation"]
    aligned = _aligned_series(run["curve"], start, end, index_returns)
    rows: list[dict[str, Any]] = []
    strategy_returns = aligned["strategy_returns"]
    for month in constants["validation_months"]:
        month_start = date.fromisoformat(f"{month}-01")
        year = month_start.year
        next_month = date(
            year + (month_start.month == 12),
            1 if month_start.month == 12 else month_start.month + 1,
            1,
        )
        month_end = min(next_month - timedelta(days=1), end)
        days = [day for day in aligned["days"] if str(month_start) < day <= str(month_end)]
        if not days:
            continue
        strategy = _period_return(strategy_returns, month_start, month_end)
        benchmark = _period_return(index_returns, month_start, month_end)
        rows.append(
            {
                "month": month,
                "observations": len(days),
                "first_date": days[0],
                "last_date": days[-1],
                "strategy_return": round(strategy, 10),
                "hs300_return": round(benchmark, 10),
                "excess": round(strategy - benchmark, 10),
            }
        )
    if len(rows) != constants["expected_validation_months"]:
        raise RuntimeError(f"R647 validation months incomplete: {run['variant']}")
    return rows


def _monthly_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(row["excess"]) for row in rows]
    positive = [row for row in rows if float(row["excess"]) > 0.0]
    negative = [row for row in rows if float(row["excess"]) < 0.0]
    zero = [row for row in rows if float(row["excess"]) == 0.0]
    positive_values = sorted((float(row["excess"]) for row in positive), reverse=True)
    positive_sum = sum(positive_values)
    if positive_sum > 0.0:
        top2 = positive_values[:2]
        top2_share = sum(top2) / positive_sum
        shares = [value / positive_sum for value in positive_values]
        hhi = sum(value * value for value in shares)
        n = len(rows)
        normalized = (hhi - 1.0 / n) / (1.0 - 1.0 / n) if n > 1 else None
    else:
        top2 = []
        top2_share = None
        hhi = None
        normalized = None
    best = max(rows, key=lambda row: float(row["excess"]))
    worst = min(rows, key=lambda row: float(row["excess"]))
    return {
        "months": len(rows),
        "positive_months": len(positive),
        "negative_months": len(negative),
        "zero_months": len(zero),
        "positive_ratio": round(len(positive) / len(rows), 6),
        "net_excess_sum": round(sum(values), 10),
        "positive_excess_sum": round(positive_sum, 10),
        "best_month": best["month"],
        "best_month_excess": round(float(best["excess"]), 10),
        "worst_month": worst["month"],
        "worst_month_excess": round(float(worst["excess"]), 10),
        "top2_months": [row["month"] for row in positive[:2]],
        "top2_positive_share": round(float(top2_share), 8) if top2_share is not None else None,
        "hhi_positive": round(float(hhi), 8) if hhi is not None else None,
        "hhi_positive_normalized": round(float(normalized), 8) if normalized is not None else None,
        "negative_month_list": [row["month"] for row in negative],
        "positive_month_list": [row["month"] for row in positive],
    }


def _subperiod_table(
    run: dict[str, Any], index_returns: dict[str, float]
) -> dict[str, Any]:
    constants = _constants()
    start, end = constants["windows"]["validation"]
    aligned = _aligned_series(run["curve"], start, end, index_returns)
    rows: list[dict[str, Any]] = []
    strategy_returns = aligned["strategy_returns"]
    for label, (part_start, part_end) in constants["validation_subperiods"].items():
        days = [day for day in aligned["days"] if str(part_start) < day <= str(part_end)]
        if not days:
            raise RuntimeError(f"R647 empty validation subperiod: {label}")
        strategy = _period_return(strategy_returns, part_start, part_end)
        benchmark = _period_return(index_returns, part_start, part_end)
        rows.append(
            {
                "subperiod": label,
                "start": str(part_start),
                "end": str(part_end),
                "observations": len(days),
                "first_return_date": days[0],
                "last_return_date": days[-1],
                "strategy_return": round(strategy, 10),
                "hs300_return": round(benchmark, 10),
                "excess": round(strategy - benchmark, 10),
            }
        )
    values = [float(row["excess"]) for row in rows]
    positive = [row for row in rows if float(row["excess"]) > 0.0]
    best = max(rows, key=lambda row: float(row["excess"]))
    worst = min(rows, key=lambda row: float(row["excess"]))
    return {
        "rows": rows,
        "summary": {
            "subperiods": len(rows),
            "positive_subperiods": len(positive),
            "positive_ratio": round(len(positive) / len(rows), 6),
            "positive_subperiod_list": [row["subperiod"] for row in positive],
            "best_subperiod": best["subperiod"],
            "best_subperiod_excess": round(float(best["excess"]), 10),
            "worst_subperiod": worst["subperiod"],
            "worst_subperiod_excess": round(float(worst["excess"]), 10),
            "net_excess_sum": round(sum(values), 10),
        },
    }


def _yearly_table(
    run: dict[str, Any], index_returns: dict[str, float]
) -> dict[str, Any]:
    constants = _constants()
    strategy_returns = _curve_returns(run["curve"])
    rows: list[dict[str, Any]] = []
    for label, (start, end) in constants["years"].items():
        strategy = _period_return(strategy_returns, start, end)
        benchmark = _period_return(index_returns, start, end)
        rows.append(
            {
                "year": label,
                "start": str(start),
                "end": str(end),
                "strategy_return": round(strategy, 10),
                "hs300_return": round(benchmark, 10),
                "excess": round(strategy - benchmark, 10),
            }
        )
    positive = [row for row in rows if float(row["excess"]) > 0.0]
    full_period = _window_period(run, "full", index_returns)
    same_sign = [
        row["year"]
        for row in rows
        if (float(row["excess"]) >= 0.0) == (float(full_period["excess"]) >= 0.0)
    ]
    return {
        "rows": rows,
        "summary": {
            "years": len(rows),
            "positive_years": len(positive),
            "positive_ratio": round(len(positive) / len(rows), 6),
            "positive_year_list": [row["year"] for row in positive],
            "full_window_sign_same_years": same_sign,
            "full_window_sign_same_count": len(same_sign),
            "full_window_excess": full_period["excess"],
        },
    }


def _distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    array = np.asarray(values, dtype=np.float64)
    return {
        "n": int(array.size),
        "p05": round(float(np.quantile(array, 0.05)), 8),
        "p50": round(float(np.quantile(array, 0.50)), 8),
        "p95": round(float(np.quantile(array, 0.95)), 8),
        "mean": round(float(array.mean()), 8),
        "positive_ratio": round(float(np.mean(array > 0.0)), 6),
    }


def _rolling_summary(
    run: dict[str, Any], index_returns: dict[str, float]
) -> dict[str, Any]:
    window = _constants()["rolling_window"]
    strategy = _curve_returns(run["curve"])
    days = sorted(strategy)
    values: list[float] = []
    excess: list[float] = []
    for index in range(window, len(days)):
        current = days[index]
        prior = days[index - window]
        strategy_return = _period_return(strategy, date.fromisoformat(prior), date.fromisoformat(current))
        benchmark_return = _period_return(index_returns, date.fromisoformat(prior), date.fromisoformat(current))
        values.append(strategy_return)
        excess.append(strategy_return - benchmark_return)
    distribution = _distribution(excess)
    frozen = (
        (_load_source()["rows"][f"{run['variant']}|full"].get("metrics") or {})
        .get("comparison", {})
        .get("rolling_252d", {})
        .get("excess_hs300", {})
    )
    checks: dict[str, Any] = {}
    for key in ("p05", "p50", "p95", "positive_ratio"):
        left = distribution.get(key)
        right = frozen.get(key)
        checks[key] = (
            isinstance(left, (int, float))
            and isinstance(right, (int, float))
            and abs(float(left) - float(right)) <= 1e-6
        )
    checks["n"] = distribution.get("n") == frozen.get("n")
    if not all(checks.values()):
        raise RuntimeError(f"R647 rolling distribution mismatch: {run['variant']}: {checks}")
    return {
        "window": window,
        "strategy": _distribution(values),
        "excess_hs300": distribution,
        "source_checks": checks,
    }


def _bootstrap_daily_excess(
    daily_excess: np.ndarray,
    *,
    block_size: int,
    paths: int,
    seed: int,
    threshold: float,
) -> dict[str, Any]:
    values = np.asarray(daily_excess, dtype=np.float64)
    observations = int(values.size)
    if observations <= block_size or not np.isfinite(values).all():
        raise RuntimeError("R647 invalid validation daily excess series")
    blocks_per_path = int(math.ceil(observations / block_size))
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, observations, size=(paths, blocks_per_path))
    indices = (starts[..., None] + np.arange(block_size)) % observations
    sampled = values[indices].reshape(paths, -1)[:, :observations]
    annualized_means = sampled.mean(axis=1) * 252.0
    ci_low, ci_high = np.quantile(annualized_means, [0.025, 0.975])
    return {
        "method": "moving_block_bootstrap_daily_excess_mean",
        "block_size": block_size,
        "paths": paths,
        "seed": seed,
        "observations": observations,
        "statistic": "annualized_arithmetic_mean_daily_excess",
        "observed_annualized_mean_excess": round(float(values.mean() * 252.0), 10),
        "mean": round(float(annualized_means.mean()), 10),
        "p025": round(float(ci_low), 10),
        "p50": round(float(np.quantile(annualized_means, 0.50)), 10),
        "p975": round(float(ci_high), 10),
        "prob_positive": round(float(np.mean(annualized_means > 0.0)), 6),
        "threshold": threshold,
        "prob_ge_threshold": round(float(np.mean(annualized_means >= threshold)), 6),
    }


def _robustness_classification(
    *,
    monthly_summary: dict[str, Any],
    subperiod_summary: dict[str, Any],
    bootstrap: dict[str, Any],
) -> dict[str, Any]:
    constants = _constants()
    positive_months = int(monthly_summary["positive_months"])
    positive_subperiods = int(subperiod_summary["positive_subperiods"])
    prob_positive = float(bootstrap["prob_positive"])
    top2_share = monthly_summary.get("top2_positive_share")
    robust = (
        positive_months >= constants["monthly_positive_min"]
        and positive_subperiods >= constants["subperiod_positive_min"]
        and prob_positive >= constants["bootstrap_positive_prob_min"]
        and isinstance(top2_share, (int, float))
        and float(top2_share) < constants["top2_positive_share_max"]
    )
    classification = "robust" if robust else "time_concentrated"
    failure_reasons: list[str] = []
    if positive_months < constants["monthly_positive_min"]:
        failure_reasons.append("positive_month_coverage_below_prereg_threshold")
    if positive_subperiods < constants["subperiod_positive_min"]:
        failure_reasons.append("positive_subperiod_coverage_below_prereg_threshold")
    if prob_positive < constants["bootstrap_positive_prob_min"]:
        failure_reasons.append("bootstrap_prob_positive_below_prereg_threshold")
    if not isinstance(top2_share, (int, float)) or float(top2_share) >= constants["top2_positive_share_max"]:
        failure_reasons.append("top2_positive_share_above_prereg_threshold")
    if robust:
        interpretation = "validation 正超额分布于多数月与多数子段，bootstrap 正概率高且未见月度集中。"
    elif (
        positive_months >= constants["monthly_positive_min"]
        and positive_subperiods >= constants["subperiod_positive_min"]
        and isinstance(top2_share, (int, float))
        and float(top2_share) < constants["top2_positive_share_max"]
    ):
        interpretation = "月度与季度覆盖过半且 top2 集中度不高，但 bootstrap 正概率远低于稳健门槛；预注册二分类仍为 time_concentrated，实质是日超额均值不稳定，应做前向 OOS 重点核查。"
    else:
        interpretation = "validation 正超额未同时满足月度覆盖、子段覆盖、bootstrap 正概率与集中度约束；应视为时间集中，前向 OOS 重点核查。"
    return {
        "classification": classification,
        "failure_reasons": failure_reasons,
        "criteria": {
            "positive_months": positive_months,
            "positive_months_required": constants["monthly_positive_min"],
            "positive_subperiods": positive_subperiods,
            "positive_subperiods_required": constants["subperiod_positive_min"],
            "bootstrap_prob_positive": prob_positive,
            "bootstrap_prob_positive_required": constants["bootstrap_positive_prob_min"],
            "top2_positive_share": top2_share,
            "top2_positive_share_required_below": constants["top2_positive_share_max"],
        },
        "robust": robust,
        "interpretation": interpretation,
    }


# ---------------------------------------------------------------------------
# R646 对照与一致性
# ---------------------------------------------------------------------------


def _reference_metrics(source: dict[str, Any]) -> dict[str, Any]:
    metrics = source["r646"]["metrics"]
    runs = source["r646_curve_runs"]
    required = ("bk6|full", "bk6|train", "bk6|validation", "bk6|recent")
    missing = [key for key in required if key not in runs]
    if missing:
        raise RuntimeError(f"R647 R646 B_K6 curve references missing: {missing}")
    return {
        "result_sha256": source["hashes"]["r646_result_sha256"],
        "classification": metrics["robustness"]["classification"],
        "robustness": metrics["robustness"],
        "bootstrap": metrics["bootstrap"],
        "concentration": metrics["concentration"]["bk6_validation_monthly"],
        "windows": metrics["windows"],
        "monthly_rows": metrics["monthly"]["validation"]["bk6"]["rows"],
        "monthly_summary": metrics["monthly"]["validation"]["bk6"]["summary"],
        "subperiod_rows": metrics["validation_subperiods"]["bk6"]["rows"],
        "subperiod_summary": metrics["validation_subperiods"]["bk6"]["summary"],
        "yearly_rows": metrics["yearly"]["bk6"]["rows"],
        "yearly_summary": metrics["yearly"]["bk6"]["summary"],
        "rolling_252d": metrics["rolling_252d"]["bk6"],
        "bh_disclosure": metrics["bh_disclosure"],
        "curve_runs": {key: runs[key] for key in required},
    }


def _rows_match(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    *,
    fields: tuple[str, ...],
    key_field: str,
) -> dict[str, Any]:
    if len(left) != len(right):
        return {"pass": False, "reason": f"row count {len(left)} != {len(right)}"}
    mismatches: list[dict[str, Any]] = []
    for left_row, right_row in zip(left, right, strict=True):
        if str(left_row.get(key_field)) != str(right_row.get(key_field)):
            mismatches.append(
                {"key": str(left_row.get(key_field)), "field": key_field, "left": left_row.get(key_field), "right": right_row.get(key_field)}
            )
            continue
        for field in fields:
            left_value = left_row.get(field)
            right_value = right_row.get(field)
            if isinstance(left_value, (int, float)) and isinstance(right_value, (int, float)):
                if abs(float(left_value) - float(right_value)) > 1e-9:
                    mismatches.append(
                        {"key": str(left_row.get(key_field)), "field": field, "left": left_value, "right": right_value}
                    )
            elif left_value != right_value:
                mismatches.append(
                    {"key": str(left_row.get(key_field)), "field": field, "left": left_value, "right": right_value}
                )
    return {"pass": not mismatches, "mismatches": mismatches}


def _summary_match(
    left: dict[str, Any], right: dict[str, Any], *, fields: tuple[str, ...]
) -> dict[str, Any]:
    mismatches: list[dict[str, Any]] = []
    for field in fields:
        left_value = left.get(field)
        right_value = right.get(field)
        if isinstance(left_value, (int, float)) and isinstance(right_value, (int, float)):
            if abs(float(left_value) - float(right_value)) > 1e-9:
                mismatches.append({"field": field, "left": left_value, "right": right_value})
        elif left_value != right_value:
            mismatches.append({"field": field, "left": left_value, "right": right_value})
    return {"pass": not mismatches, "mismatches": mismatches}


def _bootstrap_match(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "method",
        "block_size",
        "paths",
        "seed",
        "observations",
        "statistic",
        "observed_annualized_mean_excess",
        "mean",
        "p025",
        "p50",
        "p975",
        "prob_positive",
        "threshold",
        "prob_ge_threshold",
    )
    return _summary_match(left, right, fields=fields)


def _validation_identity(
    *,
    source: dict[str, Any],
    windows: dict[str, dict[str, Any]],
    monthly: dict[str, Any],
    subperiods: dict[str, Any],
    bootstrap: dict[str, Any],
    robustness: dict[str, Any],
) -> dict[str, Any]:
    reference = _reference_metrics(source)
    left_window = windows["validation"]["k6w15"]
    right_window = reference["windows"]["validation"]["bk6"]
    window_check = _summary_match(
        left_window,
        right_window,
        fields=(
            "observations",
            "strategy_return",
            "hs300_return",
            "excess",
            "excess_hs300_annual",
            "mean_daily_excess",
        ),
    )
    monthly_check = _rows_match(
        monthly["rows"],
        reference["monthly_rows"],
        fields=("observations", "first_date", "last_date", "strategy_return", "hs300_return", "excess"),
        key_field="month",
    )
    monthly_summary_check = _summary_match(
        monthly["summary"],
        reference["monthly_summary"],
        fields=(
            "months",
            "positive_months",
            "negative_months",
            "zero_months",
            "positive_ratio",
            "net_excess_sum",
            "positive_excess_sum",
            "best_month",
            "best_month_excess",
            "worst_month",
            "worst_month_excess",
            "top2_months",
            "top2_positive_share",
            "hhi_positive",
            "hhi_positive_normalized",
        ),
    )
    subperiod_check = _rows_match(
        subperiods["rows"],
        reference["subperiod_rows"],
        fields=("start", "end", "observations", "first_return_date", "last_return_date", "strategy_return", "hs300_return", "excess"),
        key_field="subperiod",
    )
    subperiod_summary_check = _summary_match(
        subperiods["summary"],
        reference["subperiod_summary"],
        fields=(
            "subperiods",
            "positive_subperiods",
            "positive_ratio",
            "positive_subperiod_list",
            "best_subperiod",
            "best_subperiod_excess",
            "worst_subperiod",
            "worst_subperiod_excess",
            "net_excess_sum",
        ),
    )
    bootstrap_check = _bootstrap_match(bootstrap, reference["bootstrap"])
    classification_check = {
        "pass": robustness["classification"] == reference["classification"],
        "left": robustness["classification"],
        "right": reference["classification"],
    }
    curve_check = {
        "pass": source["validation_curve_identity"],
        "k6w15_curve_sha256": source["rows"]["k6w15|validation"]["curve_sha256"],
        "r646_bk6_curve_sha256": source["reference_validation_curve_sha256"],
    }
    checks = {
        "curve_sha256_identical": curve_check["pass"],
        "validation_window_metrics_identical": window_check["pass"],
        "monthly_rows_identical": monthly_check["pass"],
        "monthly_summary_identical": monthly_summary_check["pass"],
        "subperiod_rows_identical": subperiod_check["pass"],
        "subperiod_summary_identical": subperiod_summary_check["pass"],
        "bootstrap_identical": bootstrap_check["pass"],
        "classification_identical": classification_check["pass"],
    }
    return {
        "pass": all(checks.values()),
        "checks": checks,
        "curve": curve_check,
        "validation_window": {
            "k6w15": left_window,
            "r646_bk6": right_window,
            "comparison": window_check,
        },
        "monthly": {"comparison": monthly_check, "summary_comparison": monthly_summary_check},
        "subperiods": {"comparison": subperiod_check, "summary_comparison": subperiod_summary_check},
        "bootstrap": {"comparison": bootstrap_check, "k6w15": bootstrap, "r646_bk6": reference["bootstrap"]},
        "classification": classification_check,
        "r646_reference": reference,
    }


def _window_comparison(
    windows: dict[str, dict[str, Any]], reference: dict[str, Any]
) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for window in _constants()["windows"]:
        left = windows[window]["k6w15"]
        right = reference["windows"][window]["bk6"]
        rows[window] = {
            "k6w15": left,
            "r646_bk6": right,
            "delta": {
                "strategy_return": round(float(left["strategy_return"]) - float(right["strategy_return"]), 10),
                "excess": round(float(left["excess"]) - float(right["excess"]), 10),
                "excess_hs300_annual": round(
                    float(left["excess_hs300_annual"]) - float(right["excess_hs300_annual"]), 10
                ),
                "mean_daily_excess": round(
                    float(left["mean_daily_excess"]) - float(right["mean_daily_excess"]), 12
                ),
            },
        }
    return rows


def _yearly_comparison(
    years: dict[str, Any], reference: dict[str, Any]
) -> dict[str, Any]:
    left_rows = years["k6w15"]["rows"]
    right_rows = reference["yearly_rows"]
    rows: list[dict[str, Any]] = []
    for left, right in zip(left_rows, right_rows, strict=True):
        rows.append(
            {
                "year": left["year"],
                "k6w15_strategy_return": left["strategy_return"],
                "hs300_return": left["hs300_return"],
                "k6w15_excess": left["excess"],
                "r646_bk6_excess": right["excess"],
                "delta_excess": round(float(left["excess"]) - float(right["excess"]), 10),
            }
        )
    return {
        "rows": rows,
        "k6w15_summary": years["k6w15"]["summary"],
        "r646_bk6_summary": reference["yearly_summary"],
    }


def _rolling_comparison(
    rolling: dict[str, Any], reference: dict[str, Any]
) -> dict[str, Any]:
    return {
        "k6w15": rolling["k6w15"],
        "r646_bk6": reference["rolling_252d"],
    }


def _source_consistency(
    source: dict[str, Any], *, manifests_before: int, manifests_after: int
) -> dict[str, Any]:
    return {
        "research_ids": ["R645", "R646", "R630"],
        "r645_result_sha256": source["hashes"]["r645_result_sha256"],
        "r645_preregistration_sha256": source["hashes"]["r645_preregistration_sha256"],
        "r645_runner_sha256": source["hashes"]["r645_runner_sha256"],
        "r646_result_sha256": source["hashes"]["r646_result_sha256"],
        "r646_preregistration_sha256": source["hashes"]["r646_preregistration_sha256"],
        "r646_runner_sha256": source["hashes"]["r646_runner_sha256"],
        "r630_result_sha256": source["hashes"]["r630_result_sha256"],
        "r630_preregistration_sha256": source["hashes"]["r630_preregistration_sha256"],
        "r630_runner_sha256": source["hashes"]["r630_runner_sha256"],
        "r645_all_90_manifests_verified": source["r645_manifest_hash_count"] == 90,
        "r630_all_18_manifests_verified": source["r630_manifest_hash_count"] == 18,
        "r646_all_12_curve_manifests_verified": source["r646_manifest_hash_count"] == 12,
        "used_manifest_count": len(source["manifests"]),
        "used_manifests": source["manifests"],
        "k6w15_cost_ladder_manifests": source["k6w15_manifest_rows"],
        "prepared_matrix_binding_sha256": source["prepared_matrix_binding_sha256"],
        "score_binding_sha256": source["score_binding_sha256"],
        "kline_full_sha256": _tree_hash(_paths()["kline"])["sha256"],
        "industry_sha256": sha256(_paths()["industry"]),
        "hs300_index_daily_sha256": _tree_hash(_paths()["kline_index_daily"])["sha256"],
        "hs300_index_enriched_sha256": _tree_hash(_paths()["kline_index_enriched"])["sha256"],
        "manifest_count_before": manifests_before,
        "manifest_count_after": manifests_after,
        "new_backtest_manifests_created": manifests_after - manifests_before,
    }


def _bh_disclosure(source: dict[str, Any]) -> dict[str, Any]:
    selected = source["r645"]["metrics"]["selected_bh_fdr"]
    bh = source["r645"]["metrics"]["bh_fdr"]
    variant = "conditional_state_ep_b_k6_w1p5"
    p_value = float(bh["p_values"][variant])
    q_value = float(bh["q_values"][variant])
    if abs(p_value - float(selected["p_value"])) > 1e-12:
        raise RuntimeError("R647 R645 BH p-value mismatch")
    if abs(q_value - float(selected["q_value"])) > 1e-12:
        raise RuntimeError("R647 R645 BH q-value mismatch")
    r646_bh = source["r646"]["metrics"]["bh_disclosure"]
    return {
        "source": "R645",
        "statistic": "newey_west_lag20_one_sided_positive_excess_vs_hs300_train_2x_then_bh_fdr_family10",
        "family_size": bh["family_size"],
        "p_value": p_value,
        "q_value": q_value,
        "threshold": float(bh["bh_q_max_reported"]),
        "q_le_threshold": bool(q_value <= float(bh["bh_q_max_reported"])),
        "bh_significant_p_le_0_05": bool(p_value <= 0.05),
        "r646_bk6_p_value": float(r646_bh["p_value"]),
        "r646_bk6_q_value": float(r646_bh["q_value"]),
        "r646_bk6_threshold": float(r646_bh["threshold"]),
        "validation_robustness_verdict": "time_concentrated",
        "relationship": "BH q 衡量 R645 train 2x 日超额均值的统计显著性，不是 validation 子时段一致性；q 显著不能放宽预注册稳健门槛，二者正交。",
    }


def _gate_results(
    *,
    source: dict[str, Any],
    runs: dict[str, dict[str, Any]],
    monthly: dict[str, dict[str, Any]],
    subperiods: dict[str, dict[str, Any]],
    years: dict[str, dict[str, Any]],
    rolling: dict[str, dict[str, Any]],
    bootstrap: dict[str, Any],
    identity: dict[str, Any],
    manifests_before: int,
    manifests_after: int,
) -> dict[str, Any]:
    constants = _constants()
    checks = {
        "source_hashes_verified": bool(source["hashes"]),
        "curves_complete_12_of_12": len(runs) == constants["curve_count"],
        "curve_hashes_match_12_of_12": all(
            run["reconstructed_curve_sha256"] == run["expected_curve_sha256"]
            for run in runs.values()
        ),
        "r645_all_90_manifests_verified": source["r645_manifest_hash_count"] == constants["expected_r645_manifest_count"],
        "r630_all_18_manifests_verified": source["r630_manifest_hash_count"] == constants["expected_r630_manifest_count"],
        "r646_all_12_curve_manifests_verified": source["r646_manifest_hash_count"] == constants["expected_r646_curve_run_count"],
        "validation_months_complete": all(
            item["summary"]["months"] == constants["expected_validation_months"]
            for item in monthly.values()
        ),
        "validation_subperiods_complete": all(
            item["summary"]["subperiods"] == 4 for item in subperiods.values()
        ),
        "full_years_complete": all(item["summary"]["years"] == 5 for item in years.values()),
        "rolling_windows_complete": all(
            item["excess_hs300"]["n"] >= constants["rolling_min_count"] for item in rolling.values()
        ),
        "rolling_matches_frozen": all(
            all(item["source_checks"].values()) for item in rolling.values()
        ),
        "bootstrap_configuration_frozen": (
            bootstrap["block_size"] == constants["bootstrap_block"]
            and bootstrap["paths"] == constants["bootstrap_paths"]
            and bootstrap["seed"] == constants["bootstrap_seed"]
            and bootstrap["observations"] == constants["expected_validation_observations"]
        ),
        "validation_curve_identity_all_checks": bool(identity["pass"]),
        "r646_reference_gate_pass": source["r646"].get("gate_results", {}).get("pass") is True,
        "manifest_counts_unchanged": manifests_after == manifests_before,
        "diagnostic_only": True,
        "known_limits_recorded": bool(_known_limits()),
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "curve_count": len(runs),
        "manifest_count_before": manifests_before,
        "manifest_count_after": manifests_after,
        "new_backtest_manifests_created": manifests_after - manifests_before,
        "do_not_promote": True,
    }


# ---------------------------------------------------------------------------
# 主研究流程
# ---------------------------------------------------------------------------


def run_study(root: Path | None = None) -> dict[str, Any]:
    paths = _paths()
    constants = _constants()
    binding = _verify_binding()
    source = binding["source"]
    manifest_dir = paths["data"] / "backtest_runs"
    manifests_before = len(list(manifest_dir.glob("*.json")))
    prepared = _load_prepared(source)
    runs = _replay_all(prepared, source)
    manifests_after = len(list(manifest_dir.glob("*.json")))
    index_returns = _index_returns(prepared["service"])

    windows: dict[str, dict[str, Any]] = {name: {} for name in constants["windows"]}
    for variant in constants["variants"]:
        for window in constants["windows"]:
            key = f"{variant}|{window}"
            windows[window][variant] = _window_period(runs[key], window, index_returns)

    monthly_rows = {
        variant: _monthly_rows(runs[f"{variant}|validation"], index_returns)
        for variant in constants["variants"]
    }
    monthly = {
        variant: {"rows": monthly_rows[variant], "summary": _monthly_summary(monthly_rows[variant])}
        for variant in constants["variants"]
    }
    subperiods = {
        variant: _subperiod_table(runs[f"{variant}|validation"], index_returns)
        for variant in constants["variants"]
    }
    years = {
        variant: _yearly_table(runs[f"{variant}|full"], index_returns)
        for variant in constants["variants"]
    }
    rolling = {
        variant: _rolling_summary(runs[f"{variant}|full"], index_returns)
        for variant in constants["variants"]
    }

    validation_aligned = _aligned_series(
        runs["k6w15|validation"]["curve"],
        *constants["windows"]["validation"],
        index_returns,
    )
    if len(validation_aligned["days"]) != constants["expected_validation_observations"]:
        raise RuntimeError(
            "R647 validation observations changed: "
            f"{len(validation_aligned['days'])} != {constants['expected_validation_observations']}"
        )
    bootstrap = _bootstrap_daily_excess(
        validation_aligned["excess"],
        block_size=constants["bootstrap_block"],
        paths=constants["bootstrap_paths"],
        seed=constants["bootstrap_seed"],
        threshold=constants["bootstrap_threshold_annual"],
    )
    beta_result = (
        source["r645"]["metrics"].get("beta_alpha_comparison", {}).get("results", {}).get(
            "conditional_state_ep_b_k6_w1p5"
        )
    )
    if beta_result is None:
        raise RuntimeError("R647 R645 K6/w1.5 beta-alpha disclosure missing")
    if abs(float(beta_result["beta"]["mean_daily_excess"]) - float(validation_aligned["excess"].mean())) > 1e-10:
        raise RuntimeError("R647 K6/w1.5 validation mean daily excess does not match R645 beta-alpha disclosure")

    robustness = _robustness_classification(
        monthly_summary=monthly["k6w15"]["summary"],
        subperiod_summary=subperiods["k6w15"]["summary"],
        bootstrap=bootstrap,
    )
    identity = _validation_identity(
        source=source,
        windows=windows,
        monthly=monthly["k6w15"],
        subperiods=subperiods["k6w15"],
        bootstrap=bootstrap,
        robustness=robustness,
    )
    reference = _reference_metrics(source)
    comparison = {
        "validation_identity": {
            "pass": identity["pass"],
            "checks": identity["checks"],
            "curve": identity["curve"],
            "validation_window": identity["validation_window"],
            "bootstrap": identity["bootstrap"],
            "classification": identity["classification"],
            "monthly_comparison": identity["monthly"]["comparison"],
            "monthly_summary_comparison": identity["monthly"]["summary_comparison"],
            "subperiod_comparison": identity["subperiods"]["comparison"],
            "subperiod_summary_comparison": identity["subperiods"]["summary_comparison"],
        },
        "r646_reference": reference,
        "windows": _window_comparison(windows, reference),
        "yearly": _yearly_comparison(years, reference),
        "rolling_252d": _rolling_comparison(rolling, reference),
    }
    source_consistency = _source_consistency(
        source,
        manifests_before=manifests_before,
        manifests_after=manifests_after,
    )
    curve_recovery = {
        "manifest_persistence_limitation": "schema_version=1 manifest outputs={} 不持久化 equity_curve；曲线由冻结 config 与 R645 prepared matrix 在内存中确定性重建。",
        "all_curve_hashes_match": all(
            run["reconstructed_curve_sha256"] == run["expected_curve_sha256"]
            for run in runs.values()
        ),
        "curve_count": len(runs),
        "new_backtest_manifests_created": manifests_after - manifests_before,
        "manifest_count_before": manifests_before,
        "manifest_count_after": manifests_after,
        "runs": [
            {
                "variant": run["variant"],
                "window": run["window"],
                "run_id": run["run_id"],
                "manifest_sha256": run["expected_manifest_sha256"],
                "expected_curve_sha256": run["expected_curve_sha256"],
                "reconstructed_curve_sha256": run["reconstructed_curve_sha256"],
                "curve_points": run["curve_points"],
                "trade_count": len(run["trades"]),
            }
            for run in runs.values()
        ],
        "k6w15_cost_ladder_manifest_count": len(source["k6w15_manifest_rows"]),
    }
    gate = _gate_results(
        source=source,
        runs=runs,
        monthly=monthly,
        subperiods=subperiods,
        years=years,
        rolling=rolling,
        bootstrap=bootstrap,
        identity=identity,
        manifests_before=manifests_before,
        manifests_after=manifests_after,
    )
    if not gate["pass"]:
        raise RuntimeError(f"R647 descriptive gates failed: {gate['failed']}")
    bh = _bh_disclosure(source)
    conclusion = "diagnostic_only"
    negative = [
        "R647 不改变 R645 的 diagnostic_simulation 身份，不产生可晋升候选，也不把 validation 转正改写成统计显著。",
        "所有子时段切片来自同一已冻结历史样本；子段一致性不是独立前向 OOS。",
        "固定当前 HS300 成分池存在幸存者偏差；K6/w1.5 的 validation 结果仍受此限制。",
        "R645 K6/w1.5 与 R644 B_K6 的 validation 2x 曲线 canonical SHA-256 相同：validation 稳健性与 B_K6 一致为 time_concentrated，full/train 更强不改变 validation 时间集中。",
        "R645 BH q=8.99293e-05 来自 train 2x 日超额检验；R646 B_K6 BH q=0.2474236536。两者 validation 曲线相同而 q 差异巨大，说明 BH 显著性主要由 train/full 表现驱动，不能当作 validation 时间稳健性证据。",
    ]
    metrics = {
        "design": _design(),
        "source_consistency": source_consistency,
        "curve_recovery": curve_recovery,
        "windows": windows,
        "monthly": {"validation": monthly},
        "validation_subperiods": subperiods,
        "yearly": years,
        "rolling_252d": rolling,
        "bootstrap": bootstrap,
        "robustness": robustness,
        "concentration": {
            "k6w15_validation_monthly": {
                key: monthly["k6w15"]["summary"][key]
                for key in (
                    "months",
                    "positive_months",
                    "negative_months",
                    "zero_months",
                    "positive_ratio",
                    "net_excess_sum",
                    "positive_excess_sum",
                    "best_month",
                    "best_month_excess",
                    "worst_month",
                    "worst_month_excess",
                    "top2_months",
                    "top2_positive_share",
                    "hhi_positive",
                    "hhi_positive_normalized",
                )
            },
            "r646_bk6_validation_monthly": reference["concentration"],
        },
        "r646_comparison": comparison,
        "bh_disclosure": bh,
        "standard_validation": _standard_validation_declaration(),
        "gate": gate,
        "known_limits": _known_limits(),
        "output_policy": _output_policy(),
    }
    source_result_hashes = [
        source["hashes"]["r645_result_sha256"],
        source["hashes"]["r646_result_sha256"],
        source["hashes"]["r630_result_sha256"],
    ]
    payload = {
        "schema_version": 1,
        "research_id": constants["research_id"],
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": source_result_hashes,
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": _output_policy(),
    }
    return payload


# ---------------------------------------------------------------------------
# Markdown、发布与 preflight
# ---------------------------------------------------------------------------


def _pct(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100.0:+.{digits}f}%"


def _ratio_pct(value: Any, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100.0:.{digits}f}%"


def _num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    source = metrics["source_consistency"]
    recovery = metrics["curve_recovery"]
    windows = metrics["windows"]
    monthly = metrics["monthly"]["validation"]
    subperiods = metrics["validation_subperiods"]
    years = metrics["yearly"]
    rolling = metrics["rolling_252d"]
    bootstrap = metrics["bootstrap"]
    robustness = metrics["robustness"]
    concentration = metrics["concentration"]["k6w15_validation_monthly"]
    comparison = metrics["r646_comparison"]
    identity = comparison["validation_identity"]
    reference = comparison["r646_reference"]
    bh = metrics["bh_disclosure"]
    labels = {
        "static_equal": "R630 static_equal",
        "conditional_equal": "R630 conditional_equal",
        "k6w15": "R645 K6/w1.5",
    }
    lines: list[str] = [
        "# R647 K6/w1.5 子时段稳健性与时间集中度审计",
        "",
        f"- Research ID：`{payload['research_id']}`",
        f"- Research type：`{payload['research_type']}`（derived attribution，只读冻结结果）",
        f"- 结论分级：`{robustness['classification']}`",
        f"- Gate：`{'PASS' if payload['gate_results']['pass'] else 'FAIL'}`",
        "- CSV/网络/定时任务：未使用；active/orders/paper/production 均未产生。",
        "",
        "## 1. 核心结论",
        "",
        f"- R645 选中变体 K6/w1.5 validation 累计超额：{_pct(windows['validation']['k6w15']['excess'])}；按 R645 gate 同口径年化为 {_pct(windows['validation']['k6w15']['excess_hs300_annual'])}。同期 static_equal 累计/年化 {_pct(windows['validation']['static_equal']['excess'])}/{_pct(windows['validation']['static_equal']['excess_hs300_annual'])}，conditional_equal 累计/年化 {_pct(windows['validation']['conditional_equal']['excess'])}/{_pct(windows['validation']['conditional_equal']['excess_hs300_annual'])}。",
        f"- **validation 曲线一致性**：K6/w1.5 与 R646 审计的 B_K6 validation 2x canonical curve SHA-256 均为 `{identity['curve']['k6w15_curve_sha256']}`，逐位相同（hash 相同即字节序列相同）；月度、四个季度与 bootstrap 全部逐项一致。",
        f"- validation 月度正超额：{concentration['positive_months']}/10；季度正超额：{subperiods['k6w15']['summary']['positive_subperiods']}/4。",
        f"- 最差月为 {concentration['worst_month']}（{_pct(concentration['worst_month_excess'])}），最好月为 {concentration['best_month']}（{_pct(concentration['best_month_excess'])}）。",
        f"- 正向月超额集中度：top2 占比 {_ratio_pct(concentration['top2_positive_share'])}，HHI={_num(concentration['hhi_positive'], 6)}，归一化 HHI={_num(concentration['hhi_positive_normalized'], 6)}。",
        f"- Bootstrap（block=20，paths=2000，seed={bootstrap['seed']}）的年化日均超额 95% CI：[{_pct(bootstrap['p025'])}, {_pct(bootstrap['p975'])}]；P(>0)={_ratio_pct(bootstrap['prob_positive'])}，P(>=-2%)={_ratio_pct(bootstrap['prob_ge_threshold'])}。",
        f"- 预注册分级：`{robustness['classification']}`。{robustness['interpretation']}",
        f"- **核心答案**：validation 稳健性与 B_K6 完全一致（同为 `time_concentrated`）；K6/w1.5 的 full 年化超额 {_pct(windows['full']['k6w15']['excess_hs300_annual'])}（B_K6 {_pct(comparison['windows']['full']['r646_bk6']['excess_hs300_annual'])}）、train 年化超额 {_pct(windows['train']['k6w15']['excess_hs300_annual'])}（B_K6 {_pct(comparison['windows']['train']['r646_bk6']['excess_hs300_annual'])}）更强，但不能改变 validation 时间集中。",
        "",
        "> 口径提醒：上述 bootstrap 统计量是 `252 × 重采样日超额算术均值`，不是 validation 累计复利超额。K6/w1.5 validation 累计超额为正（年化 +0.27%），但日超额算术均值年化为 "
        f"{_pct(bootstrap['observed_annualized_mean_excess'])}；两者受策略与指数不同复利路径影响，不可混同。",
        "",
        "## 2. 源结果、manifest 与曲线重建",
        "",
        "| 项目 | SHA-256 |",
        "| --- | --- |",
        f"| R645 result | `{source['r645_result_sha256']}` |",
        f"| R645 preregistration | `{source['r645_preregistration_sha256']}` |",
        f"| R645 runner | `{source['r645_runner_sha256']}` |",
        f"| R646 result（对照审计） | `{source['r646_result_sha256']}` |",
        f"| R646 preregistration | `{source['r646_preregistration_sha256']}` |",
        f"| R646 runner | `{source['r646_runner_sha256']}` |",
        f"| R630 result | `{source['r630_result_sha256']}` |",
        f"| R630 preregistration | `{source['r630_preregistration_sha256']}` |",
        f"| R630 runner | `{source['r630_runner_sha256']}` |",
        f"| Kline full tree | `{source['kline_full_sha256']}` |",
        f"| Industry history | `{source['industry_sha256']}` |",
        f"| HS300 index daily | `{source['hs300_index_daily_sha256']}` |",
        f"| HS300 index enriched | `{source['hs300_index_enriched_sha256']}` |",
        "",
        "schema_version=1 回测 manifest 不持久化逐日 equity_curve。本 runner 按冻结 config 与 R645 prepared matrix 在内存中重建曲线，并将 canonical curve SHA-256 与冻结 result 对账；"
        "不调用 `run_with_evidence`，不写新 manifest。",
        "",
        "| variant | window | run_id | curve points | trades | curve sha256 匹配 |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for run in recovery["runs"]:
        lines.append(
            f"| {labels[run['variant']]} | {run['window']} | `{run['run_id']}` | {run['curve_points']} | {run['trade_count']} | {'✅' if run['expected_curve_sha256'] == run['reconstructed_curve_sha256'] else '❌'} |"
        )
    lines.extend(
        [
            "",
            f"- 重建曲线：{recovery['curve_count']}/12 条，全部 curve_sha256 匹配；运行前后 backtest manifest 数量 {recovery['manifest_count_before']}→{recovery['manifest_count_after']}，新增 {recovery['new_backtest_manifests_created']}。",
            "- R645 全部 90 条、R630 全部 18 条、R646 引用的 12 条曲线 manifest 哈希与 run_id 均已核对。",
            "",
            "## 3. K6/w1.5 vs B_K6 validation 曲线一致性",
            "",
            "| 项目 | K6/w1.5 | R646 B_K6 | 一致 |",
            "| --- | ---: | ---: | --- |",
            f"| validation 2x curve sha256 | `{identity['curve']['k6w15_curve_sha256']}` | `{identity['curve']['r646_bk6_curve_sha256']}` | {'✅' if identity['curve']['pass'] else '❌'} |",
            f"| strategy_return | {_pct(identity['validation_window']['k6w15']['strategy_return'])} | {_pct(identity['validation_window']['r646_bk6']['strategy_return'])} | {'✅' if identity['checks']['validation_window_metrics_identical'] else '❌'} |",
            f"| hs300_return | {_pct(identity['validation_window']['k6w15']['hs300_return'])} | {_pct(identity['validation_window']['r646_bk6']['hs300_return'])} | {'✅' if identity['checks']['validation_window_metrics_identical'] else '❌'} |",
            f"| excess（累计） | {_pct(identity['validation_window']['k6w15']['excess'])} | {_pct(identity['validation_window']['r646_bk6']['excess'])} | {'✅' if identity['checks']['validation_window_metrics_identical'] else '❌'} |",
            f"| excess_hs300_annual | {_pct(identity['validation_window']['k6w15']['excess_hs300_annual'])} | {_pct(identity['validation_window']['r646_bk6']['excess_hs300_annual'])} | {'✅' if identity['checks']['validation_window_metrics_identical'] else '❌'} |",
            f"| mean_daily_excess | {_pct(identity['validation_window']['k6w15']['mean_daily_excess'], 4)} | {_pct(identity['validation_window']['r646_bk6']['mean_daily_excess'], 4)} | {'✅' if identity['checks']['validation_window_metrics_identical'] else '❌'} |",
            f"| observations | {identity['validation_window']['k6w15']['observations']} | {identity['validation_window']['r646_bk6']['observations']} | {'✅' if identity['checks']['validation_window_metrics_identical'] else '❌'} |",
            "",
        ]
    )
    for key, value in identity["checks"].items():
        lines.append(f"- `{key}`：{'✅' if value else '❌'}")
    lines.extend(
        [
            "",
            "> 结论：K6/w1.5 与 B_K6 的 validation 曲线在 canonical SHA-256 层面完全相同（同一 186 点权益曲线、185 个日收益观测），因此两者的 validation 月度、季度、bootstrap 与时间集中度结论必然相同；这是字节级同一性，不是近似相似。",
            "",
            "## 4. Validation 逐月超额",
            "",
            "| 月份 | 观测日 | K6/w1.5 策略 | HS300 | K6/w1.5 超额 | B_K6 超额 | 差异 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    reference_monthly = {row["month"]: row for row in reference["monthly_rows"]}
    for row in monthly["k6w15"]["rows"]:
        ref = reference_monthly[row["month"]]
        lines.append(
            f"| {row['month']} | {row['observations']} | {_pct(row['strategy_return'])} | {_pct(row['hs300_return'])} | {_pct(row['excess'])} | {_pct(ref['excess'])} | {_pct(row['excess'] - ref['excess'])} |"
        )
    month_summary = monthly["k6w15"]["summary"]
    lines.extend(
        [
            "",
            f"- 正超额月：{month_summary['positive_months']}/10（{', '.join(month_summary['positive_month_list'])}）；负超额月：{month_summary['negative_months']}/10（{', '.join(month_summary['negative_month_list'])}）。",
            f"- 月超额净和：{_pct(month_summary['net_excess_sum'])}；正超额和：{_pct(month_summary['positive_excess_sum'])}；top2 月份：{', '.join(month_summary['top2_months'])}，top2 正占比 {_ratio_pct(month_summary['top2_positive_share'])}。",
            "",
            "## 5. Validation 子时段超额",
            "",
            "| 子段 | 区间 | 观测日 | K6/w1.5 策略 | HS300 | K6/w1.5 超额 | B_K6 超额 | 差异 |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    reference_subperiods = {row["subperiod"]: row for row in reference["subperiod_rows"]}
    for row in subperiods["k6w15"]["rows"]:
        ref = reference_subperiods[row["subperiod"]]
        lines.append(
            f"| {row['subperiod']} | {row['start']}..{row['end']} | {row['observations']} | {_pct(row['strategy_return'])} | {_pct(row['hs300_return'])} | {_pct(row['excess'])} | {_pct(ref['excess'])} | {_pct(row['excess'] - ref['excess'])} |"
        )
    sub_summary = subperiods["k6w15"]["summary"]
    lines.extend(
        [
            "",
            f"- 正超额子段：{sub_summary['positive_subperiods']}/4（{', '.join(sub_summary['positive_subperiod_list'])}）。",
            f"- 最好子段：{sub_summary['best_subperiod']} {_pct(sub_summary['best_subperiod_excess'])}；最差子段：{sub_summary['worst_subperiod']} {_pct(sub_summary['worst_subperiod_excess'])}。",
            "",
            "## 6. Full 窗口逐年超额",
            "",
            "| year | K6/w1.5 策略 | HS300 | K6/w1.5 超额 | B_K6 超额 | 差异 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in comparison["yearly"]["rows"]:
        lines.append(
            f"| {row['year']} | {_pct(row['k6w15_strategy_return'])} | {_pct(row['hs300_return'])} | {_pct(row['k6w15_excess'])} | {_pct(row['r646_bk6_excess'])} | {_pct(row['delta_excess'])} |"
        )
    year_summary = years["k6w15"]["summary"]
    lines.extend(
        [
            "",
            f"- K6/w1.5 正超额年份：{year_summary['positive_years']}/5（{', '.join(year_summary['positive_year_list'])}）。",
            f"- 与 full 窗口正号一致的年份：{year_summary['full_window_sign_same_count']}/5。",
            "",
            "## 7. 滚动 252 日超额分布",
            "",
            "| variant | n | p05 | p50 | p95 | 均值 | 正值比例 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for variant in labels:
        row = rolling[variant]["excess_hs300"]
        lines.append(
            f"| {labels[variant]} | {row['n']} | {_pct(row['p05'])} | {_pct(row['p50'])} | {_pct(row['p95'])} | {_pct(row['mean'])} | {_ratio_pct(row['positive_ratio'])} |"
        )
    ref_rolling = reference["rolling_252d"]["excess_hs300"]
    lines.extend(
        [
            f"| R646 B_K6 | {ref_rolling['n']} | {_pct(ref_rolling['p05'])} | {_pct(ref_rolling['p50'])} | {_pct(ref_rolling['p95'])} | {_pct(ref_rolling['mean'])} | {_ratio_pct(ref_rolling['positive_ratio'])} |",
            "",
            "滚动分布已与 R645/R630 冻结 `rolling_252d.excess_hs300` 的 p05/p50/p95、n 与正值比例逐项对账；B_K6 为 R646 冻结结果。",
            "",
            "## 8. Bootstrap 稳健性",
            "",
            "| 指标 | K6/w1.5 | R646 B_K6 |",
            "| --- | ---: | ---: |",
            f"| statistic | `{bootstrap['statistic']}` | `{reference['bootstrap']['statistic']}` |",
            f"| observations | {bootstrap['observations']} | {reference['bootstrap']['observations']} |",
            f"| block / paths / seed | {bootstrap['block_size']} / {bootstrap['paths']} / {bootstrap['seed']} | {reference['bootstrap']['block_size']} / {reference['bootstrap']['paths']} / {reference['bootstrap']['seed']} |",
            f"| observed annualized mean daily excess | {_pct(bootstrap['observed_annualized_mean_excess'])} | {_pct(reference['bootstrap']['observed_annualized_mean_excess'])} |",
            f"| bootstrap mean | {_pct(bootstrap['mean'])} | {_pct(reference['bootstrap']['mean'])} |",
            f"| 95% CI | [{_pct(bootstrap['p025'])}, {_pct(bootstrap['p975'])}] | [{_pct(reference['bootstrap']['p025'])}, {_pct(reference['bootstrap']['p975'])}] |",
            f"| median | {_pct(bootstrap['p50'])} | {_pct(reference['bootstrap']['p50'])} |",
            f"| P(mean > 0) | {_ratio_pct(bootstrap['prob_positive'])} | {_ratio_pct(reference['bootstrap']['prob_positive'])} |",
            f"| P(mean >= -2%) | {_ratio_pct(bootstrap['prob_ge_threshold'])} | {_ratio_pct(reference['bootstrap']['prob_ge_threshold'])} |",
            "",
            "## 9. 月度集中度",
            "",
            "| 指标 | K6/w1.5 | R646 B_K6 |",
            "| --- | ---: | ---: |",
            f"| positive_months | {concentration['positive_months']}/10 | {reference['concentration']['positive_months']}/10 |",
            f"| negative_months | {concentration['negative_months']}/10 | {reference['concentration']['negative_months']}/10 |",
            f"| net_excess_sum | {_pct(concentration['net_excess_sum'])} | {_pct(reference['concentration']['net_excess_sum'])} |",
            f"| positive_excess_sum | {_pct(concentration['positive_excess_sum'])} | {_pct(reference['concentration']['positive_excess_sum'])} |",
            f"| best_month | {concentration['best_month']} {_pct(concentration['best_month_excess'])} | {reference['concentration']['best_month']} {_pct(reference['concentration']['best_month_excess'])} |",
            f"| worst_month | {concentration['worst_month']} {_pct(concentration['worst_month_excess'])} | {reference['concentration']['worst_month']} {_pct(reference['concentration']['worst_month_excess'])} |",
            f"| top2_positive_share | {_ratio_pct(concentration['top2_positive_share'])} | {_ratio_pct(reference['concentration']['top2_positive_share'])} |",
            f"| hhi_positive | {_num(concentration['hhi_positive'], 8)} | {_num(reference['concentration']['hhi_positive'], 8)} |",
            f"| hhi_positive_normalized | {_num(concentration['hhi_positive_normalized'], 8)} | {_num(reference['concentration']['hhi_positive_normalized'], 8)} |",
            "",
            "## 10. 与 R646 的对照：相同与不同",
            "",
            "| 窗口 | K6/w1.5 excess_hs300_annual | B_K6 excess_hs300_annual | 差异 | K6/w1.5 累计超额 | B_K6 累计超额 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for window in ("full", "train", "validation", "recent"):
        row = comparison["windows"][window]
        lines.append(
            f"| {window} | {_pct(row['k6w15']['excess_hs300_annual'])} | {_pct(row['r646_bk6']['excess_hs300_annual'])} | {_pct(row['delta']['excess_hs300_annual'])} | {_pct(row['k6w15']['excess'])} | {_pct(row['r646_bk6']['excess'])} |"
        )
    lines.extend(
        [
            "",
            "- **相同**：validation 曲线 canonical SHA-256 相同；validation 的逐月、四个季度、bootstrap、集中度与分级全部相同，结论均为 `time_concentrated`。",
            f"- **不同**：full 年化超额 K6/w1.5 {_pct(windows['full']['k6w15']['excess_hs300_annual'])} vs B_K6 {_pct(comparison['windows']['full']['r646_bk6']['excess_hs300_annual'])}（差 {_pct(comparison['windows']['full']['delta']['excess_hs300_annual'])}）；train {_pct(windows['train']['k6w15']['excess_hs300_annual'])} vs {_pct(comparison['windows']['train']['r646_bk6']['excess_hs300_annual'])}（差 {_pct(comparison['windows']['train']['delta']['excess_hs300_annual'])}）；recent {_pct(windows['recent']['k6w15']['excess_hs300_annual'])} vs {_pct(comparison['windows']['recent']['r646_bk6']['excess_hs300_annual'])}（差 {_pct(comparison['windows']['recent']['delta']['excess_hs300_annual'])}）。",
            "- 这些 full/train/recent 差异来自 K6/w1.5 的 w_max=1.5 在非 validation 区间改变仓位权重，而 validation 区间两条曲线完全相同；因此 full/train 更强不是 validation 稳健性的证据。",
            "",
            "## 11. BH 显著性与稳健性的关系",
            "",
            "| 指标 | R645 K6/w1.5 | R646 B_K6 |",
            "| --- | ---: | ---: |",
            f"| BH p-value | {bh['p_value']:.10g} | {bh['r646_bk6_p_value']:.10g} |",
            f"| BH q-value | {bh['q_value']:.10g} | {bh['r646_bk6_q_value']:.10g} |",
            f"| q <= {bh['threshold']:.2f} | {'是' if bh['q_le_threshold'] else '否'} | {'是' if bh['r646_bk6_q_value'] <= bh['r646_bk6_threshold'] else '否'} |",
            f"| validation 稳健分级 | `{robustness['classification']}` | `{reference['classification']}` |",
            "",
            "BH q 来自 R645 train 2x 日超额对 HS300 的 Newey-West 单侧检验，再对 10 个候选做 Benjamini-Hochberg 校正；它回答的是 train 窗口均值是否显著为正，不回答 validation 正超额是否均匀分布于各月各季。"
            f"K6/w1.5 的 q={bh['q_value']:.6g} 显著，而 R646 B_K6 的 q={bh['r646_bk6_q_value']:.6g} 不显著，但两者 validation 曲线完全相同——这正说明 BH 显著性差异主要来自 train/full 表现，不能用来推翻或放宽 validation 时间集中结论。",
            "",
            "## 12. 结论分级与前向 OOS 要求",
            "",
            f"- **{robustness['classification']}**：正超额月度 {concentration['positive_months']}/10、季度 {sub_summary['positive_subperiods']}/4，覆盖达到多数；但 bootstrap P(>0)={_ratio_pct(bootstrap['prob_positive'])} 远低于预注册的 90% 稳健门槛；top2 正占比 {_ratio_pct(concentration['top2_positive_share'])} 未超过 80%。",
            "- 因此不能把 R645 披露的 validation 年化 +0.27% 解读为时间上稳健。更准确的描述是：正超额覆盖略过半，但分布不足以抵消 2025-08/09 的大幅落后与日超额均值的不稳定。",
            "- 由于 validation 曲线与 R646 B_K6 完全相同，R646 的 `time_concentrated` 结论原样适用于 K6/w1.5；full/train 更强不改变这一结论。",
            "- 前向 OOS 必须在冻结 R647 后另起研究，唯一候选仍为 K6/w1.5；不得按 OOS 结果回选 K=5/7、w_max 或阈值。",
            "- 前向 OOS 至少覆盖四个连续季度，并显式包含高 beta/指数急涨情景；主统计口径仍用日超额均值 bootstrap，同时披露累计复利超额，避免把两者混同。",
            "- 继续保持 R645 10 点 family 的 BH q 披露；R647 不改变 q=8.99293e-05、不产生晋升。",
            "",
            "## 13. 门禁与限制",
            "",
            f"- Gate checks：{sum(1 for value in payload['gate_results']['checks'].values() if value)}/{len(payload['gate_results']['checks'])} 通过；failed={payload['gate_results']['failed']}。",
            "- 所有结果来自冻结权益曲线与冻结 HS300 指数日线；没有网络、采集、定时任务、新 run_id、选参或新晋升。",
        ]
    )
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## 14. 冻结源哈希清单",
            "",
            "### 14.1 使用的 12 条重建 manifest 与 curve",
            "",
            "| variant | window | run_id | manifest sha256 | curve sha256 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for run in sorted(recovery["runs"], key=lambda item: (item["variant"], item["window"])):
        lines.append(
            f"| {labels[run['variant']]} | {run['window']} | `{run['run_id']}` | `{run['manifest_sha256']}` | `{run['expected_curve_sha256']}` |"
        )
    lines.extend(
        [
            "",
            "### 14.2 R645 K6/w1.5 完整 9 条 cost ladder manifest",
            "",
            "| window | cost | run_id | manifest sha256 |",
            "| --- | --- | --- | --- |",
        ]
    )
    for row in source["k6w15_cost_ladder_manifests"]:
        lines.append(
            f"| {row['window']} | {row['cost']} | `{row['run_id']}` | `{row['manifest_sha256']}` |"
        )
    lines.append("")
    return "\n".join(lines)


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str) -> Any:
    paths = _paths()
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                paths["data"],
                preregistration_path=paths["prereg"],
                result=result,
                markdown=markdown,
                operation="r647_k6w15_subperiod_robustness_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R647: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    paths = _paths()
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": payload["research_id"],
            "research_type": payload["research_type"],
            "runner": _constants()["runner"],
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": verify_sidecar(paths["prereg"]),
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": payload["metrics"],
            "source_result_hashes": payload["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    published = _publish_with_retry(result=envelope, markdown=render_markdown(payload))
    return published.__dict__


def preflight(root: Path | None = None) -> dict[str, Any]:
    paths = _paths()
    binding = _verify_binding()
    if not paths["result"].exists() and not paths["markdown"].exists():
        return {
            "state": "frozen_unrun",
            "preregistration_sha256": binding["preregistration_sha256"],
        }
    if not paths["result"].is_file() or not paths["markdown"].is_file():
        raise RuntimeError("R647 result pair incomplete")
    result_hash = verify_sidecar(paths["result"])
    markdown_hash = verify_sidecar(paths["markdown"])
    result = ResearchResultEnvelope.model_validate_json(paths["result"].read_bytes())
    preregistration = ResearchPreregistration.model_validate(binding["prereg"])
    errors = validate_result_for_preregistration(
        preregistration,
        result,
        preregistration_sha256=binding["preregistration_sha256"],
    )
    if errors:
        raise RuntimeError(f"R647 contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R647 descriptive gate failed")
    ledger = audit_research_bindings(
        paths["data"],
        [
            {
                "name": "r647_k6w15_subperiod_robustness",
                "operation": "r647_k6w15_subperiod_robustness_published",
                "research_id": _constants()["research_id"],
                "evidence_paths": [str(paths["result"]), str(paths["markdown"])],
            }
        ],
    )
    if len(ledger) != 1:
        raise RuntimeError("R647 ledger audit did not return exactly one record")
    return {
        "state": "published",
        "preregistration_sha256": binding["preregistration_sha256"],
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "gate": result.gate_results,
        "classification": result.metrics.get("robustness", {}).get("classification"),
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def _write_attempt(exc: Exception) -> None:
    paths = _paths()
    if paths["attempt"].exists():
        return
    payload = {
        "research_id": "R647",
        "research_type": RESEARCH_TYPE,
        "failed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "error_type": type(exc).__name__,
        "error": str(exc),
        "traceback": traceback.format_exc(),
        "runner_sha256": sha256(Path(__file__).resolve()),
        "known_limits": "失败 attempt；冻结结果/预注册不覆盖，后续按规范改用 R647A。",
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["attempt"], raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    args = parser.parse_args()
    try:
        if args.freeze_preregistration:
            print(json.dumps({"preregistration": str(freeze_preregistration().relative_to(_project_root()))}))
            return 0
        if args.design_check:
            print(json.dumps(_design(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        if args.preflight:
            print(json.dumps(preflight(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        paths = _paths()
        if paths["result"].exists() or paths["markdown"].exists():
            raise FileExistsError("R647 result already exists")
        payload = run_study()
        published = publish_result(payload)
        print(
            json.dumps(
                {
                    "research_id": payload["research_id"],
                    "conclusion": payload["conclusion"],
                    "classification": payload["metrics"]["robustness"]["classification"],
                    "gate": payload["gate_results"]["pass"],
                    "published_result": str(published.get("result_path")),
                    "result_sha256": published.get("result_sha256"),
                    "markdown_sha256": published.get("markdown_sha256"),
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - fail-closed attempt evidence
        if not args.freeze_preregistration and not args.design_check:
            try:
                _write_attempt(exc)
            except Exception as evidence_exc:  # noqa: BLE001
                print(f"R647: attempt evidence write failed: {evidence_exc}", file=sys.stderr)
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
