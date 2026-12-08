#!/usr/bin/env python3
"""R642A: 双 sleeve 固定权重混合（R642 披露修复延续）。

纯历史 diagnostic_simulation。动机：R630 conditional validation -5.07% 比
static13 -14.35% 好 9.28pp，但 full/recent 略输。本轮问：两个 sleeve 收益层
固定权重混合 r_mix=(1-w)*r_static + w*r_conditional 能否平滑窗口表现，让
validation 逼近 -2%。

方法（冻结）：
- 18 条 sleeve 曲线（static_equal 9 + conditional_equal 9）从 R630 冻结
  manifest 用 R637A 曲线确定性重建方法重放（service.run +
  BacktestResultPolicy(include_monte_carlo=False)），逐条核对 curve_sha256；
  不一致即 fail 停查。不重跑回测、不新增 run_id。
- 混合：逐日 r_mix=(1-w)*r_static+w*r_conditional，w∈{0.25,0.5,0.75}，
  期初按权重分配、逐日再平衡到固定权重。成本已含在各 sleeve 曲线内，无杠杆。
- train 选 w（train 2x 混合 excess Sharpe 降序，并列取 annual excess 高者）；
  validation 确认；recent/full 披露。
- 14 条 gate 照抄 R578/R630 语义，primary=选中 w 混合，control=static13。

不采集、不同步、不定时、不联网、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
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
    "r642a_dual_sleeve_blend_preregistration.json"
)


def _paths() -> dict[str, Path]:
    research = ROOT / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "prereg": ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r642a_dual_sleeve_blend_result.json",
        "markdown": research / "r642a_dual_sleeve_blend_result.md",
        "attempt": research / "r642a_attempt1_failure.json",
        "kline": ROOT / "data" / "kline_daily_enriched",
        "kline_index_daily": ROOT / "data" / "kline_index_daily",
        "kline_index_enriched": ROOT / "data" / "kline_index_enriched",
        "v3": ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "current_members": ROOT / "data" / "hs300" / "current_members.json",
        "r642_prereg": research / "r642_dual_sleeve_blend_preregistration.json",
        "r642_result": research / "r642_dual_sleeve_blend_result.json",
        "r642_markdown": research / "r642_dual_sleeve_blend_result.md",
        "r642_runner": ROOT / "scripts" / "research_r642_dual_sleeve_blend.py",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r637a_prereg": research / "r637a_validation_failure_attribution_preregistration.json",
        "r637a_result": research / "r637a_validation_failure_attribution_result.json",
        "r637a_markdown": research / "r637a_validation_failure_attribution_result.md",
        "r637a_runner": ROOT / "scripts" / "research_r637a_validation_failure_attribution.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


def _constants() -> dict[str, Any]:
    return {
        "research_id": "R642A",
        "runner": "scripts/research_r642a_dual_sleeve_blend.py",
        "start": date(2022, 5, 5),
        "train_end": date(2024, 12, 31),
        "validation_start": date(2025, 1, 1),
        "validation_end": date(2025, 10, 13),
        "recent_start": date(2025, 10, 14),
        "end": date(2026, 11, 5),
        "coverage_start": date(2022, 1, 5),
        "coverage_end": date(2024, 12, 31),
        "coverage_threshold": 0.95,
        "expected_fixed_symbols": 283,
        "expected_prepared_dates": {
            "full": 1169,
            "train": 725,
            "validation": 265,
            "recent": 338,
        },
        "windows": {
            "full": (date(2022, 5, 5), date(2026, 11, 5)),
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "costs": {
            "full": ("2x", "3x", "5x"),
            "train": ("2x", "3x"),
            "validation": ("2x", "3x"),
            "recent": ("2x", "3x"),
        },
        "sleeve_variants": ("static_equal", "conditional_equal"),
        "score_fields": {
            "static_equal": "core_score",
            "conditional_equal": "score",
        },
        "blend_weights": (0.25, 0.5, 0.75),
        "control_variant": "static_equal",
        "control_label": "static13",
        "expected_source_hashes": {
            "r642_result_sha256": "6c516ee529d5394f7eeaff7f201a309ac7a58ce631392b2b2f4a0ab90ff7d659",
            "r642_preregistration_sha256": "91ae1b1ac6a6521855dd6990c7aa32e63211ddd0eb3512e1b39b6b7572d53519",
            "r630_result_sha256": "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b",
            "r630_preregistration_sha256": "2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da",
            "r630_runner_sha256": "f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e",
            "r637a_result_sha256": "5c76e5d883e4de915225e807ddeaa192918bfa3a9c9a01f50b17443e245e773f",
            "r637a_preregistration_sha256": "8051be5939bf4e7414fc1b4767fe79c1fd2190438d23fab91d7755f17b017df7",
            "r637a_runner_sha256": "993b3d6daf2838c95c23e807429c7c1ea4993f9f188391fbdbb11d8ac00874a1",
        },
        "expected_kline_full": "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b",
        "expected_kline_windows": {
            "train": "4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6",
            "validation": "1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b",
            "recent": "ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b",
        },
        "kline_load_ranges": {
            "train": (date(2022, 1, 5), date(2024, 12, 31)),
            "validation": (date(2024, 9, 3), date(2025, 10, 13)),
            "recent": (date(2025, 6, 16), date(2026, 11, 5)),
        },
        "expected_industry_sha256": "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f",
        "expected_membership_sha256": "3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d",
        "expected_current_members_sha256": "10249d5ed94ffd03fb2802013bf22da35ff2bb2300d478c3da606fa285403139",
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
    }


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


@lru_cache(maxsize=None)
def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


@lru_cache(maxsize=None)
def _r635() -> Any:
    return _load_module("research_r635_core_extension_portfolio")


@lru_cache(maxsize=None)
def _r578() -> Any:
    return _r630().R578


@lru_cache(maxsize=None)
def _r554() -> Any:
    return _r630().R554


@lru_cache(maxsize=None)
def _r533() -> Any:
    return _load_module("research_r533_core_formal_portfolio")


@lru_cache(maxsize=None)
def _r601() -> Any:
    return _load_module("research_r601_r578_parameter_grid")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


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
    except FileExistsError:
        raise
    finally:
        temporary.unlink(missing_ok=True)
    sidecar = path.with_name(path.name + ".sha256")
    sidecar.write_text(f"{sha256(path)}  {path.name}\n", encoding="ascii")


def _tree_hash(root: Path, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    return _r630().tree_hash(root, start, end)


# ---------------------------------------------------------------------------
# 冻结源加载与 18 条 sleeve 曲线重建
# ---------------------------------------------------------------------------


def _expected_runs() -> dict[str, dict[str, Any]]:
    """从 R630 冻结 result 读取 18 条 sleeve 的 run_id/manifest_sha256/curve_sha256。"""
    paths = _paths()
    r630 = json.loads(paths["r630_result"].read_text(encoding="utf-8"))
    variants = r630["metrics"]["variants"]
    output: dict[str, dict[str, Any]] = {}
    for variant in ("static_equal", "conditional_equal"):
        for window in ("full", "train", "validation", "recent"):
            for cost in ("2x", "3x", "5x"):
                if cost not in variants[variant][window]:
                    continue
                row = variants[variant][window][cost]
                key = f"{variant}|{window}|{cost}"
                output[key] = {
                    "run_id": str(row["run_id"]),
                    "manifest_sha256": str(row["manifest_sha256"]),
                    "curve_sha256": str(row["metrics"]["comparison"]["curve_sha256"]),
                    "manifest_path": str(row["formal_evidence"]["manifest_path"]),
                    "stats": row["stats"],
                    "trade_count": row["trade_count"],
                    "formal_evidence": row["formal_evidence"],
                }
    if len(output) != 18:
        raise RuntimeError(f"R642 expected 18 sleeve runs, got {len(output)}")
    return output


def _load_source() -> dict[str, Any]:
    paths = _paths()
    constants = _constants()
    actual_hashes = {
        "r642_result_sha256": verify_sidecar(paths["r642_result"]),
        "r642_preregistration_sha256": verify_sidecar(paths["r642_prereg"]),
        "r630_result_sha256": verify_sidecar(paths["r630_result"]),
        "r630_preregistration_sha256": verify_sidecar(paths["r630_prereg"]),
        "r630_runner_sha256": sha256(paths["r630_runner"]),
        "r637a_result_sha256": verify_sidecar(paths["r637a_result"]),
        "r637a_preregistration_sha256": verify_sidecar(paths["r637a_prereg"]),
        "r637a_runner_sha256": sha256(paths["r637a_runner"]),
    }
    for name, expected in constants["expected_source_hashes"].items():
        if expected is None:
            continue
        if actual_hashes[name] != expected:
            raise RuntimeError(f"R642 source hash mismatch: {name}")
    r630 = json.loads(paths["r630_result"].read_text(encoding="utf-8"))
    if r630.get("research_id") != "R630":
        raise RuntimeError("R642 source identity mismatch")
    expected_runs = _expected_runs()
    manifests: dict[str, dict[str, Any]] = {}
    for key, row in expected_runs.items():
        manifest_path = paths["data"] / row["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != row["manifest_sha256"]:
            raise RuntimeError(f"R642 run manifest hash mismatch: {key}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != row["run_id"]:
            raise RuntimeError(f"R642 manifest run_id mismatch: {key}")
        manifests[key] = {
            "path": row["manifest_path"],
            "sha256": manifest_sha,
            "runtime_code_sha256": (manifest.get("runtime") or {}).get("code_sha256"),
        }
    return {"r630": r630, "expected_runs": expected_runs, "manifests": manifests, "hashes": actual_hashes}


def _load_prepared() -> dict[str, Any]:
    """加载 R630 冻结的固定池 + prepared matrix（含 core_score 与 score 字段）。"""
    return _r630()._load_fixed_panel_and_prepared(ROOT)


def _replay_run(binding: dict[str, Any], variant: str, window: str, cost: str) -> dict[str, Any]:
    """R637A 曲线确定性重建：冻结 config + prepared matrix -> service.run，核对 curve_sha256。"""
    r533 = _r533()
    constants = _constants()
    start, end = constants["windows"][window]
    prepared = binding["prepared_by_window"][window]
    p5 = binding["p5"]
    service = binding["service"]
    score_field = constants["score_fields"][variant]
    config = r533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=10,
        max_hold_days=60,
        cost_label=cost,
        score_field=score_field,
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": binding["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    from app.backtest.strategy import BacktestResultPolicy

    result = service.run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R642 replay error {variant}|{window}|{cost}: {result.error}")
    curve = list(result.equity_curve)
    curve_sha = hashlib.sha256(_canonical(curve)).hexdigest()
    return {
        "variant": variant,
        "window": window,
        "cost": cost,
        "label": f"r642_replay_{variant}_{window}_{cost}",
        "start": str(start),
        "end": str(end),
        "run_id": None,
        "curve": curve,
        "trades": [dict(trade) for trade in result.trades],
        "trade_count": len(result.trades),
        "stats": dict(result.stats),
        "reconstructed_curve_sha256": curve_sha,
        "curve_points": len(curve),
    }


def _replay_all(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    constants = _constants()
    source = _load_source()
    expected = source["expected_runs"]
    output: dict[str, dict[str, Any]] = {}
    for variant in constants["sleeve_variants"]:
        for window in constants["windows"]:
            for cost in constants["costs"][window]:
                key = f"{variant}|{window}|{cost}"
                print(f"R642A: replay {key}", flush=True)
                run = _replay_run(binding, variant, window, cost)
                if run["reconstructed_curve_sha256"] != expected[key]["curve_sha256"]:
                    raise RuntimeError(
                        f"R642 curve hash mismatch {key}: "
                        f"{run['reconstructed_curve_sha256']} != {expected[key]['curve_sha256']}"
                    )
                run["expected_curve_sha256"] = expected[key]["curve_sha256"]
                run["expected_manifest_sha256"] = expected[key]["manifest_sha256"]
                run["expected_run_id"] = expected[key]["run_id"]
                run["manifest_path"] = expected[key]["manifest_path"]
                output[key] = run
    if len(output) != 18:
        raise RuntimeError(f"R642 replay count {len(output)} != 18")
    return output


# ---------------------------------------------------------------------------
# 混合、统计与选 w
# ---------------------------------------------------------------------------


def _blend_curve(
    static_run: dict[str, Any],
    conditional_run: dict[str, Any],
    w: float,
) -> list[dict[str, Any]]:
    """逐日 r_mix=(1-w)*r_static+w*r_conditional，期初按权重分配、逐日再平衡。"""
    r554 = _r554()
    static_returns = r554._curve_returns(static_run["curve"])
    conditional_returns = r554._curve_returns(conditional_run["curve"])
    dates = sorted(set(static_returns).intersection(conditional_returns))
    if not dates:
        raise RuntimeError("R642 blend: no overlapping dates between sleeves")
    curve: list[dict[str, Any]] = [{"date": dates[0], "value": 1.0}]
    equity = 1.0
    for day in dates[1:]:
        r_static = static_returns[day]
        r_conditional = conditional_returns[day]
        r_mix = (1.0 - w) * r_static + w * r_conditional
        equity *= 1.0 + r_mix
        curve.append({"date": day, "value": equity})
    return curve


def _blend_stats(curve: list[dict[str, Any]]) -> dict[str, Any]:
    r554 = _r554()
    returns = r554._curve_returns(curve)
    values = [float(point["value"]) for point in curve]
    total_return = values[-1] / values[0] - 1.0 if values[0] > 0 else 0.0
    n = len(returns)
    annual_return = (1.0 + total_return) ** (252.0 / n) - 1.0 if n > 0 and total_return > -1.0 else 0.0
    array = np.asarray(list(returns.values()), dtype=np.float64)
    std = float(np.std(array)) if array.size > 1 else 0.0
    sharpe = float(np.mean(array) / std * math.sqrt(252.0)) if std > 0 else 0.0
    peak = values[0]
    max_drawdown = 0.0
    for value in values:
        peak = max(peak, value)
        if peak > 0:
            max_drawdown = min(max_drawdown, value / peak - 1.0)
    return {
        "total_return": round(total_return, 8),
        "annual_return": round(annual_return, 8),
        "sharpe": round(sharpe, 8),
        "max_drawdown": round(max_drawdown, 8),
        "avg_exposure": 1.0,
        "n_trades": None,
    }


def _blend_run(
    static_run: dict[str, Any],
    conditional_run: dict[str, Any],
    w: float,
    window: str,
    cost: str,
) -> dict[str, Any]:
    curve = _blend_curve(static_run, conditional_run, w)
    start, end = _constants()["windows"][window]
    return {
        "label": f"r642_blend_w{w}_{window}_{cost}",
        "variant": f"blend_w{w}",
        "window": window,
        "cost": cost,
        "start": str(start),
        "end": str(end),
        "curve": curve,
        "stats": _blend_stats(curve),
        # sleeve 内部交易数之和；逐日再平衡换手不按离散 trade 计数（成本已含在各 sleeve 曲线）。
        "trade_count": int(static_run["trade_count"] or 0) + int(conditional_run["trade_count"] or 0),
        "formal_evidence": None,
        "blend_weight": w,
    }


def _relative_metrics_for_blend(
    full_run: dict[str, Any],
    recent_run: dict[str, Any],
    validation_run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r554 = _r554()
    r578 = _r578()
    full = r554._period_comparison(full_run, hs300, equal_weight)
    recent = r554._period_comparison(recent_run, hs300, equal_weight)
    validation = r554._period_comparison(validation_run, hs300, equal_weight)
    full_obs = int(full["returns_observations"])
    recent_obs = int(recent["returns_observations"])
    validation_obs = int(validation["returns_observations"])
    excess_annual = _annualize(float(full["excess_hs300"]), full_obs)
    excess_recent = _annualize(float(recent["excess_hs300"]), recent_obs)
    validation_excess = _annualize(float(validation["excess_hs300"]), validation_obs)
    strategy_annual = float(full_run["stats"].get("annual_return") or 0.0)
    strategy_sharpe = float(full_run["stats"].get("sharpe") or 0.0)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0 else None
    downside, upside = r578._capture_proxy(full)
    return {
        "excess_hs300_annual": round(excess_annual, 8),
        "excess_hs300_recent": round(excess_recent, 8),
        "excess_sharpe": round(excess_annual / vol_proxy, 8) if vol_proxy and vol_proxy > 0 else None,
        "downside_capture": round(downside, 8) if downside is not None else None,
        "upside_capture": round(upside, 8) if upside is not None else None,
        "validation_excess_hs300_annual": round(validation_excess, 8),
        "full_comparison": full,
        "recent_comparison": recent,
        "validation_comparison": validation,
        "strategy_vol_proxy": round(vol_proxy, 8) if vol_proxy is not None else None,
    }


def _annualize(total_return: float, observations: int) -> float:
    if observations <= 0 or total_return <= -1.0:
        raise ValueError("cannot annualize return")
    years = observations / 252.0
    return float((1.0 + total_return) ** (1.0 / years) - 1.0)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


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


# ---------------------------------------------------------------------------
# 14 条 gate（照抄 R578/R630 语义）
# ---------------------------------------------------------------------------


def _gate_definitions() -> dict[str, Any]:
    return dict(_r630().GATE_DEFINITIONS)


def _stress_gate_key(gates: dict[str, Any]) -> str:
    known = {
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
        "upside_capture_min_defensive",
        "validation_beats_static_control",
        "validation_excess_noise_floor",
    }
    candidates = [key for key in gates if key not in known]
    if len(candidates) != 1:
        raise RuntimeError(f"cannot resolve stress gate key from {sorted(gates)}")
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
        {"check": stress_key, "prereg_keys": [stress_key], "kind": "stress", "threshold": gates[stress_key], "operator": ">="},
        {"check": "upside_capture_min_defensive", "prereg_keys": ["upside_capture_min_defensive"], "kind": "relative", "metric": "upside_capture", "threshold": 0.0, "operator": ">"},
        {"check": f"validation_beats_{control_label}_control", "prereg_keys": [f"validation_beats_{control_label}_control"], "kind": "comparator", "window": "validation", "threshold": 0.0, "operator": "spread>"},
        {"check": "validation_excess_noise_floor", "prereg_keys": ["validation_excess_noise_floor"], "kind": "relative", "metric": "validation_excess_hs300_annual", "threshold": -0.02, "operator": ">="},
    )


def _evaluate_gate(
    primary_variant: str,
    control_variant: str,
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    runs: dict[str, dict[str, Any]],
    gates: dict[str, Any],
    formal_evidence_passed: bool,
) -> dict[str, Any]:
    control_label = "static"
    control_display = "static13"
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
    stress_excess = _annualize(
        float(stress_3x["excess_hs300"]), int(stress_3x["returns_observations"])
    )
    stress_key = _stress_gate_key(gates)
    max_avg_exposure = 1.0  # 混合为固定权重全额投资，无杠杆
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
        "formal_evidence_all_passed": formal_evidence_passed,
        f"full_beats_{control_label}_control": full_primary > full_control,
        "full_excess_annual_min": full_primary >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        f"recent_beats_{control_label}_control": recent_primary > recent_control,
        "recent_excess_annual_positive": recent_primary > 0.0,
        stress_key: stress_excess >= float(gates[stress_key]),
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        f"validation_beats_{control_label}_control": validation_primary > validation_control,
        "validation_excess_noise_floor": validation_primary >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in _gate_table_specs(control_label, gates):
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
        "control_display": control_display,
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


# ---------------------------------------------------------------------------
# BH-FDR、parameter_mc、beta/alpha
# ---------------------------------------------------------------------------


def _attach_bh_fdr(
    points: list[dict[str, Any]],
    raw_train_2x: dict[str, dict[str, Any]],
    baseline_raw: dict[str, Any],
) -> dict[str, Any]:
    constants = _constants()
    p_values: list[float] = []
    for point in points:
        w = float(point["params"]["blend_weight"])
        stats = _r601()._nw_one_sided(
            _r601()._daily_delta(raw_train_2x[point["parameter"]], baseline_raw)
        )
        point["p_value"] = stats["p_value"]
        point["nw_t"] = stats["nw_t"]
        point["mean_daily_delta"] = stats["mean_daily_delta"]
        point["n_dates"] = stats["n_dates"]
        if point["p_value"] is None:
            raise RuntimeError(f"R642 missing NW p-value for w={w}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = round(float(q_value), 10) if q_value is not None else None
        if point["q_value"] is None:
            raise RuntimeError(f"R642 missing BH q-value for {point['parameter']}")
        point["bh_significant_q_le_0_20"] = float(point["q_value"]) <= constants["bh_q_max"]
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    return {
        "method": "newey_west_lag20_one_sided_positive_then_benjamini_hochberg",
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "baseline": "static_equal control (R630 static13)",
        "newey_west_lag": constants["nw_lag"],
        "bh_q_max_reported": constants["bh_q_max"],
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "q_le_0_20": [point["parameter"] for point in points if point["bh_significant_q_le_0_20"]],
    }


def _standard_parameter_mc_diagnostic(points: list[dict[str, Any]]) -> dict[str, Any]:
    constraints = {
        "min_train_annual": 0.0,
        "max_mdd": -0.20,
        "min_trades": 20,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {},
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


def _hac_ols_beta(
    excess_returns: np.ndarray, index_returns: np.ndarray, *, lag: int = 20
) -> dict[str, Any]:
    y = np.asarray(excess_returns, dtype=np.float64)
    x = np.asarray(index_returns, dtype=np.float64)
    n = len(y)
    if n <= lag + 2 or n < 3:
        return {
            "status": "insufficient_observations",
            "observations": n,
            "newey_west_lag": lag,
            "beta": None,
            "beta_newey_west_t": None,
            "beta_p_two_sided": None,
            "alpha_daily": None,
            "alpha_annualized": None,
            "alpha_newey_west_t": None,
            "alpha_p_two_sided": None,
            "r_squared": None,
        }
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    inv_xtx = np.linalg.inv(xtx)
    coef = inv_xtx @ design.T @ y
    residuals = y - design @ coef
    scores = design * residuals[:, None]
    meat = scores.T @ scores
    for lag_i in range(1, lag + 1):
        weight = 1.0 - lag_i / (lag + 1.0)
        left = scores[lag_i:].T @ scores[:-lag_i]
        meat += weight * (left + left.T)
    covariance = inv_xtx @ meat @ inv_xtx
    se_alpha = float(math.sqrt(max(float(covariance[0, 0]), 0.0)))
    se_beta = float(math.sqrt(max(float(covariance[1, 1]), 0.0)))
    alpha = float(coef[0])
    beta = float(coef[1])
    if se_beta == 0.0:
        raise RuntimeError("R642 HAC regression beta standard error is zero")
    beta_t = beta / se_beta
    beta_p_two = math.erfc(abs(beta_t) / math.sqrt(2.0))
    alpha_t = alpha / se_alpha if se_alpha > 0.0 else None
    alpha_p_two = math.erfc(abs(alpha_t) / math.sqrt(2.0)) if alpha_t is not None else None
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - float(np.mean(y))) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0.0 else None
    return {
        "status": "ok",
        "observations": n,
        "newey_west_lag": lag,
        "beta": round(beta, 10),
        "beta_newey_west_t": round(beta_t, 8),
        "beta_p_two_sided": round(beta_p_two, 12),
        "alpha_daily": round(alpha, 12),
        "alpha_annualized": round(alpha * 252.0, 12),
        "alpha_cumulative": round(alpha * n, 12),
        "alpha_newey_west_t": round(alpha_t, 8) if alpha_t is not None else None,
        "alpha_p_two_sided": round(alpha_p_two, 12) if alpha_p_two is not None else None,
        "r_squared": round(r_squared, 10) if r_squared is not None else None,
        "mean_daily_excess": round(float(np.mean(y)), 12),
        "mean_daily_index": round(float(np.mean(x)), 12),
    }


def _beta_alpha_validation(
    blend_run: dict[str, Any], hs300: dict[str, float]
) -> dict[str, Any]:
    r554 = _r554()
    blend_returns = r554._curve_returns(blend_run["curve"])
    start = date.fromisoformat(blend_run["start"])
    end = date.fromisoformat(blend_run["end"])
    days = [day for day in sorted(blend_returns) if start < date.fromisoformat(day) <= end]
    excess = np.asarray([blend_returns[day] - hs300.get(day, 0.0) for day in days], dtype=np.float64)
    index = np.asarray([hs300.get(day, 0.0) for day in days], dtype=np.float64)
    return _hac_ols_beta(excess, index, lag=_constants()["nw_lag"])


def _monthly_excess(
    blend_run: dict[str, Any],
    static_run: dict[str, Any],
    conditional_run: dict[str, Any],
    hs300: dict[str, float],
) -> list[dict[str, Any]]:
    r554 = _r554()
    blend_returns = r554._curve_returns(blend_run["curve"])
    static_returns = r554._curve_returns(static_run["curve"])
    conditional_returns = r554._curve_returns(conditional_run["curve"])
    rows: list[dict[str, Any]] = []
    for year in sorted({day[:4] for day in blend_returns}):
        year_start = date(int(year), 1, 1)
        year_end = date(int(year), 12, 31)
        for month in range(1, 13):
            month_start = date(int(year), month, 1)
            if month == 12:
                month_end = date(int(year), 12, 31)
            else:
                month_end = date(int(year), month + 1, 1) - __import__("datetime").timedelta(days=1)
            days = [day for day in sorted(blend_returns) if month_start <= date.fromisoformat(day) <= month_end]
            if not days:
                continue
            blend_ret = r554._period_return(blend_returns, month_start, month_end)
            static_ret = r554._period_return(static_returns, month_start, month_end)
            cond_ret = r554._period_return(conditional_returns, month_start, month_end)
            hs_ret = r554._period_return(hs300, month_start, month_end)
            rows.append(
                {
                    "year": year,
                    "month": month,
                    "blend_excess_hs300": round(blend_ret - hs_ret, 8),
                    "static_excess_hs300": round(static_ret - hs_ret, 8),
                    "conditional_excess_hs300": round(cond_ret - hs_ret, 8),
                    "blend_minus_static": round(blend_ret - static_ret, 8),
                    "blend_minus_conditional": round(blend_ret - cond_ret, 8),
                    "n_days": len(days),
                }
            )
    return rows


# ---------------------------------------------------------------------------
# prereg 绑定
# ---------------------------------------------------------------------------


def _snapshot_binding(root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any]) -> dict[str, Any]:
    full = _tree_hash(_paths()["kline"])
    through_cutoff = _tree_hash(_paths()["kline"], None, _constants()["end"])
    windows: dict[str, Any] = {}
    for window, (_, end) in _constants()["windows"].items():
        load_start = date.fromisoformat(str(prepared_matrix[window]["start"]))
        item = {
            **_tree_hash(_paths()["kline"], load_start, end),
            "load_start": str(load_start),
            "load_end": str(end),
        }
        windows[window] = item
    pairs = _r578().load_confirmed_pairs(root)
    if len(pairs) != 73:
        raise RuntimeError(f"confirmed pair count changed: {len(pairs)} != 73")
    pair_hash = _r578().confirmed_pair_hash(pairs)
    v3 = _tree_hash(_paths()["v3"])
    return {
        "kline_daily_enriched_full": full,
        "kline_daily_enriched_through_2026_11_05": through_cutoff,
        "kline_daily_enriched_windows": windows,
        "v3_timeseries": v3,
        "membership_sha256": sha256(_paths()["membership"]),
        "industry_sha256": sha256(_paths()["industry"]),
        "confirmed_pair_count": len(pairs),
        "confirmed_pairs_sha256": pair_hash,
        "current_members": universe["current_members"],
        "coverage_window": universe["coverage_window"],
        "coverage_threshold": universe["coverage_threshold"],
        "selected_count": universe["summary"]["selected_count"],
        "selected_symbols_sha256": universe["selected_symbols_sha256"],
        "coverage_table_sha256": universe["coverage_table_sha256"],
        "exclusion_table_sha256": universe["exclusion_table_sha256"],
        "pit_end": _constants()["end"],
    }


def _runtime_binding() -> dict[str, Any]:
    return _r630()._runtime_binding()


def _input_hashes(
    snapshot: dict[str, Any],
    runtime_binding: dict[str, Any],
    prepared_matrix: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, str]:
    hashes: dict[str, str] = dict(source["hashes"])
    for key, row in source["expected_runs"].items():
        label = key.replace("|", "_")
        hashes[f"{label}_manifest_sha256"] = row["manifest_sha256"]
        hashes[f"{label}_curve_sha256"] = row["curve_sha256"]
    hashes["kline_daily_enriched_full"] = snapshot["kline_daily_enriched_full"]["sha256"]
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    hashes["v3_timeseries_sha256"] = snapshot["v3_timeseries"]["sha256"]
    hashes["industry_history_sha256"] = snapshot["industry_sha256"]
    hashes["membership_daily_snapshots_sha256"] = snapshot["membership_sha256"]
    hashes["current_members_sha256"] = sha256(_paths()["current_members"])
    hashes["confirmed_pairs_sha256"] = snapshot["confirmed_pairs_sha256"]
    hashes["runtime_code_sha256"] = runtime_binding["code_sha256"]
    for name, value in runtime_binding["files"].items():
        hashes[f"runtime_code_file_{name}"] = value
    hashes["prepared_matrix_full"] = _canonical_sha256(prepared_matrix["full"])
    hashes["prepared_matrix_train"] = _canonical_sha256(prepared_matrix["train"])
    hashes["prepared_matrix_validation"] = _canonical_sha256(prepared_matrix["validation"])
    hashes["prepared_matrix_recent"] = _canonical_sha256(prepared_matrix["recent"])
    return hashes


def scientific_design() -> dict[str, Any]:
    constants = _constants()
    return {
        "question": (
            "双 sleeve 收益层固定权重混合 r_mix=(1-w)*r_static+w*r_conditional"
            "（w∈{0.25,0.5,0.75}，逐日再平衡）能否平滑窗口表现，使 validation 超额逼近 -2%？"
        ),
        "hypothesis": (
            "conditional 的防御 beta 与 static13 的进攻 alpha 在收益层线性混合可降低"
            "validation 超额的下行波动，选中 w 的 validation 超额≥-2% 且不劣于两 sleeve 的窗口短板。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "portfolio_binding_required": True,
        "sleeve_source": "R630 frozen manifests (static_equal 9 + conditional_equal 9)",
        "curve_recovery": "R637A deterministic reconstruction from frozen config + prepared matrix",
        "blend_weights": list(constants["blend_weights"]),
        "blend_mechanic": (
            "daily r_mix=(1-w)*r_static+w*r_conditional; initial capital split by weight; "
            "daily rebalance to fixed weights; costs already embedded in sleeve curves; no leverage"
        ),
        "selection": {
            "selection_window": "train",
            "selection_cost": "2x",
            "metric": "excess_sharpe_desc",
            "tie_breaker": "annual_excess_hs300_desc",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
        },
        "windows": {window: [str(start), str(end)] for window, (start, end) in constants["windows"].items()},
        "costs": {window: list(costs) for window, costs in constants["costs"].items()},
        "nw_lag": constants["nw_lag"],
        "bh_q_max": constants["bh_q_max"],
        "bootstrap_block": constants["bootstrap_block"],
        "bootstrap_paths": constants["bootstrap_paths"],
        "gbm": {
            "required": False,
            "reason": "R642A 混合是两 sleeve 冻结曲线的线性收益混合，无独立 GBM 模型；gbm 不适用。",
        },
        "parameter_mc": {
            "required": True,
            "selector": "select_standard_parameter",
            "selection_metric": "train_2x_excess_sharpe_desc",
            "tie_breaker": "train_2x_annual_excess_hs300_desc",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "R642A 是两 sleeve 冻结曲线的线性收益混合诊断，无独立 GBM 模型或新策略声明；gbm 不适用。",
            },
            "parameter_mc": {
                "required": True,
                "status": "complete",
                "selection_policy": "train_select_validation_confirm",
                "selection_metric": "train_2x_excess_sharpe_desc",
                "grid_size": 3,
                "recent_used_for_selection": False,
            },
        },
    }


def _known_limits() -> list[str]:
    return [
        "R642A 是诊断模拟：混合曲线由两条冻结 sleeve 曲线逐日收益线性混合得到，无独立回测 run，不产生新 run_id。",
        "manifest schema v1 不持久化逐日 equity_curve；18 条 sleeve 曲线由冻结 config + prepared matrix 在内存中确定性重建，并以冻结 curve_sha256 逐字节校验。",
        "固定当前成分池有幸存者偏差；HS300 行业权重为成员等权代理。",
        "beta/alpha 与逐月对照均为历史条件描述，不构成因果或前向可交易证据。",
        "成本已含在各 sleeve 曲线内；混合无额外交易成本、无杠杆。",
    ]


def _output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(f"R642 preregistration already exists: {paths['prereg']}")
    source = _load_source()
    loaded = _load_prepared()
    universe = loaded["universe"]
    prepared_matrix = loaded["prepared_matrix"]
    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = _runtime_binding()
    input_hashes = _input_hashes(snapshot, runtime_binding, prepared_matrix, source)
    design = scientific_design()
    gates = _gate_definitions()
    payload = {
        "schema_version": 1,
        "research_id": "R642A",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r642a_dual_sleeve_blend.py",
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r630_sleeve_curves",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "gate_definitions": gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": snapshot,
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared_matrix,
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **runtime_binding,
            },
            "sleeve_run_binding": {
                "run_count": 18,
                "runs": [
                    {
                        "key": key,
                        "run_id": row["run_id"],
                        "manifest_path": row["manifest_path"],
                        "manifest_sha256": row["manifest_sha256"],
                        "curve_sha256": row["curve_sha256"],
                    }
                    for key, row in source["expected_runs"].items()
                ],
            },
            "gate_evaluation_policy": {
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "primary": "selected blend w vs static13 control",
                "control": "R630 static_equal (static13)",
                "beats_checks": "primary minus control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "any_fail_conclusion": "rejected",
                "gate_table_row_count": 14,
                "prereg_gate_key_count": len(gates),
                "formal_evidence_policy": (
                    "18 条冻结 manifest 全 saved/passed 且 curve_sha256 核对一致；"
                    "混合无独立 run，formal_evidence 以 sleeve 冻结证据承载（diagnostic 口径）。"
                ),
            },
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "sample": {
            "windows": {window: [str(start), str(end)] for window, (start, end) in _constants()["windows"].items()},
            "source_result": str(paths["r630_result"].relative_to(paths["root"])),
            "source_preregistration": str(paths["r630_prereg"].relative_to(paths["root"])),
            "curve_recovery_runner": str(paths["r637a_runner"].relative_to(paths["root"])),
            "benchmark": "000300.SH",
            "industry_source": str(paths["industry"].relative_to(paths["root"])),
            "membership_source": str(paths["membership"].relative_to(paths["root"])),
            "data_cutoff": "2026-11-05",
            "sleeve_runs": {
                "static_equal": 9,
                "conditional_equal": 9,
            },
            "blend_grid": {"weights": list(_constants()["blend_weights"]), "windows": 4},
        },
        "gates": {
            **gates,
            "known_limits": _known_limits(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "universe_policy=fixed_current_constituents and historical_pit_claim=false are fixed before any return run",
            "18 sleeve curves are reconstructed from frozen R630 manifests using the R637A deterministic method and every curve_sha256 must match",
            "R630 full/window kline trees, v3 tree, industry hash, membership hash, current members hash and 73 pair hash are bound",
            "prepared matrix symbols/dates/rows/close_sha256 measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "R630 and R637A runner/preregistration/result hashes are bound",
            "blend is daily r_mix=(1-w)*r_static+w*r_conditional with daily rebalance to fixed weights; costs already in sleeve curves; no leverage",
            "train selects w by train 2x blend excess Sharpe desc; tie-breaker train annual excess desc; validation/recent/full never used for selection",
            "BH-FDR across 3 w points on train 2x blend daily excess vs static baseline NW20; not used as selection filter",
            "R578/R630 14 admission checks / 15 gate keys are copied verbatim; no threshold relaxation",
            "formal_evidence check requires all 18 frozen manifests saved/passed and curve_sha256 matched (blend has no independent run; diagnostic caliber documented)",
            "pure historical data only, cutoff 2026-11-05; no forward collection, sync, scheduler or network",
            "output_policy all false/null; no orders, paper target or active version",
        ],
        "output_policy": _output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != "R642A" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R642A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R642A runner hash no longer matches preregistration")
    source = _load_source()
    # 只核对源与 sleeve 绑定哈希（prepared matrix 在 with_prepared 分支核对）
    for name in ("r630_result_sha256", "r630_preregistration_sha256", "r630_runner_sha256"):
        if prereg.input_hashes.get(name) != source["hashes"][name]:
            raise RuntimeError(f"R642 input changed: {name}")
    for key, row in source["expected_runs"].items():
        label = key.replace("|", "_")
        if prereg.input_hashes.get(f"{label}_manifest_sha256") != row["manifest_sha256"]:
            raise RuntimeError(f"R642 input changed: {label}_manifest_sha256")
        if prereg.input_hashes.get(f"{label}_curve_sha256") != row["curve_sha256"]:
            raise RuntimeError(f"R642 input changed: {label}_curve_sha256")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "prereg": prereg,
        "source": source,
    }
    if with_prepared:
        loaded = _load_prepared()
        universe = loaded["universe"]
        snapshot = _snapshot_binding(root, universe, loaded["prepared_matrix"])
        frozen_snapshot = prereg.parameters["snapshot_binding"]
        for key in (
            "kline_daily_enriched_full",
            "kline_daily_enriched_through_2026_11_05",
            "v3_timeseries",
        ):
            if snapshot[key]["sha256"] != frozen_snapshot[key]["sha256"]:
                raise RuntimeError(f"R642 input changed: {key}")
        for key in ("membership_sha256", "industry_sha256", "confirmed_pairs_sha256"):
            if snapshot[key] != frozen_snapshot[key]:
                raise RuntimeError(f"R642 input changed: {key}")
        for window, item in snapshot["kline_daily_enriched_windows"].items():
            if item["sha256"] != frozen_snapshot["kline_daily_enriched_windows"][window]["sha256"]:
                raise RuntimeError(f"R642 window kline tree changed: {window}")
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R642 prepared matrix binding mismatch")
        if universe["selected_symbols_sha256"] != frozen_snapshot["selected_symbols_sha256"]:
            raise RuntimeError("R642 fixed universe changed")
        result.update(loaded)
        result["snapshot_binding"] = snapshot
        result["runtime_code_binding"] = _runtime_binding()
    return result


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R642A",
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": _gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "sleeve_run_count": 18,
    }


# ---------------------------------------------------------------------------
# 主研究流程
# ---------------------------------------------------------------------------


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    paths = _paths()
    constants = _constants()
    binding = _verify_binding(root, with_prepared=True)
    source = binding["source"]
    runs = _replay_all(binding)

    hs300 = _r554()._load_hs300_returns(binding["service"])
    equal_weight = _r554()._load_equal_weight_returns(binding["candidate_panel"])

    # static13 控制组相对指标（从重建曲线计算，与 R630 冻结值核对）
    static_full = runs["static_equal|full|2x"]
    static_recent = runs["static_equal|recent|2x"]
    static_validation = runs["static_equal|validation|2x"]
    control_relative = _relative_metrics_for_blend(
        static_full, static_recent, static_validation, hs300, equal_weight
    )

    # 3 个 w × 4 窗口 × 各成本 的混合
    blend_runs: dict[str, dict[str, Any]] = {}
    for w in constants["blend_weights"]:
        w_label = f"blend_w{w}"
        for window in constants["windows"]:
            for cost in constants["costs"][window]:
                static_run = runs[f"static_equal|{window}|{cost}"]
                conditional_run = runs[f"conditional_equal|{window}|{cost}"]
                blend_run = _blend_run(static_run, conditional_run, w, window, cost)
                blend_runs[f"{w_label}|{window}|{cost}"] = blend_run

    # 每 w 的相对指标（full/recent/validation 2x）
    blend_relative: dict[str, dict[str, Any]] = {}
    for w in constants["blend_weights"]:
        w_label = f"blend_w{w}"
        blend_relative[w_label] = _relative_metrics_for_blend(
            blend_runs[f"{w_label}|full|2x"],
            blend_runs[f"{w_label}|recent|2x"],
            blend_runs[f"{w_label}|validation|2x"],
            hs300,
            equal_weight,
        )

    def _blend_metric_row(run: dict[str, Any], window: str, cost: str) -> dict[str, Any]:
        return {
            "label": run["label"],
            "window": window,
            "cost": cost,
            "start": run["start"],
            "end": run["end"],
            "stats": run["stats"],
            "trade_count": int(run["trade_count"] or 0),
            "metrics": {"curve_points": len(run["curve"])},
        }

    # train 选 w：train 2x 混合 excess Sharpe 降序，并列取 annual excess 高者
    train_points: list[dict[str, Any]] = []
    for w in constants["blend_weights"]:
        w_label = f"blend_w{w}"
        train_run = blend_runs[f"{w_label}|train|2x"]
        train_metrics = _relative_metrics_for_blend(
            train_run,
            blend_runs[f"{w_label}|recent|2x"],
            blend_runs[f"{w_label}|validation|2x"],
            hs300,
            equal_weight,
        )
        train_points.append(
            {
                "parameter": w_label,
                "params": {"blend_weight": w},
                "train": _blend_metric_row(train_run, "train", "2x"),
                "train_3x": _blend_metric_row(blend_runs[f"{w_label}|train|3x"], "train", "3x"),
                "validation": _blend_metric_row(blend_runs[f"{w_label}|validation|2x"], "validation", "2x"),
                "validation_3x": _blend_metric_row(blend_runs[f"{w_label}|validation|3x"], "validation", "3x"),
                "full": {
                    cost: _blend_metric_row(blend_runs[f"{w_label}|full|{cost}"], "full", cost)
                    for cost in constants["costs"]["full"]
                },
                "recent": {
                    cost: _blend_metric_row(blend_runs[f"{w_label}|recent|{cost}"], "recent", cost)
                    for cost in constants["costs"]["recent"]
                },
                "train_excess_sharpe": train_metrics["excess_sharpe"],
                "train_annual_excess": train_metrics["excess_hs300_annual"],
                "validation_excess_annual": blend_relative[w_label]["validation_excess_hs300_annual"],
                "recent_excess_annual": blend_relative[w_label]["excess_hs300_recent"],
                "full_excess_annual": blend_relative[w_label]["excess_hs300_annual"],
            }
        )
    ranked = sorted(
        train_points,
        key=lambda p: (
            -(p["train_excess_sharpe"] if p["train_excess_sharpe"] is not None else -999.0),
            -p["train_annual_excess"],
        ),
    )
    selected_point = ranked[0]
    selected_w_label = str(selected_point["parameter"])
    selected_w = float(selected_point["params"]["blend_weight"])

    # BH-FDR：3 个 w 的 train 2x 混合日超额（相对 static 基线）NW20
    raw_train_2x = {
        point["parameter"]: blend_runs[f"{point['parameter']}|train|2x"]
        for point in train_points
    }
    baseline_raw = runs["static_equal|train|2x"]
    bh_fdr = _attach_bh_fdr(train_points, raw_train_2x, baseline_raw)

    # parameter_mc 真调 select_standard_parameter
    parameter_mc_diagnostic = _standard_parameter_mc_diagnostic(train_points)

    selected_relative = blend_relative[selected_w_label]

    # bootstrap（选中 w 的 train/validation/recent 2x 真实混合曲线）
    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": constants["bootstrap_block"],
        "bootstrap_paths": constants["bootstrap_paths"],
        "windows": {
            "train_2x": bootstrap_equity_curve(
                blend_runs[f"{selected_w_label}|train|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64201,
            ),
            "validation_2x": bootstrap_equity_curve(
                blend_runs[f"{selected_w_label}|validation|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64202,
            ),
            "recent_2x": bootstrap_equity_curve(
                blend_runs[f"{selected_w_label}|recent|2x"]["curve"],
                block_size=constants["bootstrap_block"],
                bootstrap_paths=constants["bootstrap_paths"],
                seed=64204,
            ),
        },
    }

    # standard validation receipt：真调 select_standard_parameter + 真实 artifacts
    parameter_artifacts: list[dict[str, Any]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r642_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": point["parameter"],
                    "train": {
                        "annual_return": point["train"]["stats"]["annual_return"],
                        "max_drawdown": point["train"]["stats"]["max_drawdown"],
                    },
                    "validation": (
                        {"annual_return": point["validation"]["stats"]["annual_return"]}
                        if point is selected_point
                        else None
                    ),
                }
                for point in train_points
            ],
            "bootstrap": bootstrap,
        }
        parameter_artifacts = build_standard_parameter_artifacts(
            plot_payload,
            Path(raw_dir),
            prefix="r642a_dual_sleeve_blend_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }
    validation_gate_passed = bool(
        float(selected_relative["validation_excess_hs300_annual"]) >= -0.02
    )
    parameter_mc = {
        "status": "complete",
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "grid_size": len(train_points),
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
            "validation_gate_passed": validation_gate_passed,
            "full_3x_excess_min": 0.06,
        },
        "bootstrap": bootstrap,
        "diagnostic_selector": parameter_mc_diagnostic,
        "artifacts": parameter_artifacts,
    }
    standard_validation = build_standard_validation_receipt(
        scientific_design()["standard_validation"]["gbm"],
        parameter_mc,
        artifacts=parameter_artifacts,
    )
    checked_standard_validation = check_standard_validation_constraints(
        standard_validation, research_type=RESEARCH_TYPE
    )
    if not checked_standard_validation["pass"]:
        raise RuntimeError(
            f"R642 standard validation failed: {checked_standard_validation['errors']}"
        )

    # 选中 w 的 beta/alpha（validation，NW20）
    selected_beta_alpha = _beta_alpha_validation(
        blend_runs[f"{selected_w_label}|validation|2x"], hs300
    )
    # 每个 w 的 validation beta/alpha
    blend_beta_alpha: dict[str, dict[str, Any]] = {}
    for w in constants["blend_weights"]:
        w_label = f"blend_w{w}"
        blend_beta_alpha[w_label] = _beta_alpha_validation(
            blend_runs[f"{w_label}|validation|2x"], hs300
        )

    # 逐月超额对照（选中 w，validation 窗口）
    monthly_rows = _monthly_excess(
        blend_runs[f"{selected_w_label}|validation|2x"],
        runs["static_equal|validation|2x"],
        runs["conditional_equal|validation|2x"],
        hs300,
    )
    # 2025-08/09 改善
    subperiod_rows = [
        row for row in monthly_rows if (row["year"] == "2025" and row["month"] in (8, 9))
    ]

    # formal_evidence：18 条冻结 manifest 全 saved/passed 且 curve_sha256 核对一致
    formal_passed = True
    formal_details: list[dict[str, Any]] = []
    for key, run in runs.items():
        manifest_row = source["expected_runs"][key]
        evidence = manifest_row["formal_evidence"]
        saved = evidence.get("persistence") == "saved"
        lookahead = evidence.get("lookahead") == "passed"
        timing = evidence.get("execution_timing") == "passed"
        curve_ok = run["reconstructed_curve_sha256"] == run["expected_curve_sha256"]
        ok = saved and lookahead and timing and curve_ok
        formal_passed = formal_passed and ok
        formal_details.append(
            {
                "key": key,
                "run_id": run["expected_run_id"],
                "manifest_sha256": run["expected_manifest_sha256"],
                "persistence": evidence.get("persistence"),
                "lookahead": evidence.get("lookahead"),
                "execution_timing": evidence.get("execution_timing"),
                "curve_sha256_match": curve_ok,
                "pass": ok,
            }
        )

    # 14 gate
    gates = _gate_definitions()
    gate = _evaluate_gate(
        primary_variant=selected_w_label,
        control_variant="static_equal",
        primary_relative=selected_relative,
        control_relative=control_relative,
        hs300=hs300,
        equal_weight=equal_weight,
        runs=blend_runs,
        gates=gates,
        formal_evidence_passed=formal_passed,
    )
    # mirror 披露：static13 作为 primary、选中混合作为 control 的同一 14 条语义
    mirror_gate = _evaluate_gate(
        primary_variant="static_equal",
        control_variant=selected_w_label,
        primary_relative=control_relative,
        control_relative=selected_relative,
        hs300=hs300,
        equal_weight=equal_weight,
        runs={**runs, **blend_runs},
        gates=gates,
        formal_evidence_passed=formal_passed,
    )
    gate["mirror"] = {
        "primary": "static_equal",
        "control": selected_w_label,
        "checks": mirror_gate["checks"],
        "failed": mirror_gate["failed"],
        "pass": mirror_gate["pass"],
        "table": mirror_gate["table"],
    }
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")

    curve_recovery = {
        "manifest_persistence_limitation": (
            "schema_version=1 manifest outputs={} and does not persist equity_curve; "
            "18 sleeve curves were deterministically reconstructed in memory from frozen "
            "config and prepared matrix, then SHA-256 matched against frozen curve_sha256."
        ),
        "new_backtest_manifests_created": 0,
        "all_curve_hashes_match": all(
            run["reconstructed_curve_sha256"] == run["expected_curve_sha256"]
            for run in runs.values()
        ),
        "runs": [
            {
                "variant": run["variant"],
                "window": run["window"],
                "cost": run["cost"],
                "run_id": run["expected_run_id"],
                "manifest_sha256": run["expected_manifest_sha256"],
                "expected_curve_sha256": run["expected_curve_sha256"],
                "reconstructed_curve_sha256": run["reconstructed_curve_sha256"],
                "curve_points": run["curve_points"],
                "trade_count": len(run["trades"]),
            }
            for run in runs.values()
        ],
    }

    blend_table: list[dict[str, Any]] = []
    for w in constants["blend_weights"]:
        w_label = f"blend_w{w}"
        for window in ("full", "train", "validation", "recent"):
            for cost in constants["costs"][window]:
                row = blend_runs[f"{w_label}|{window}|{cost}"]
                blend_table.append(
                    {
                        "blend_weight": w,
                        "window": window,
                        "cost": cost,
                        "total_return": row["stats"]["total_return"],
                        "annual_return": row["stats"]["annual_return"],
                        "sharpe": row["stats"]["sharpe"],
                        "max_drawdown": row["stats"]["max_drawdown"],
                        "curve_points": len(row["curve"]),
                    }
                )

    metrics = {
        "design": scientific_design(),
        "source_consistency": {
            "r630_result_sha256": source["hashes"]["r630_result_sha256"],
            "r630_preregistration_sha256": source["hashes"]["r630_preregistration_sha256"],
            "r630_runner_sha256": source["hashes"]["r630_runner_sha256"],
            "manifests": source["manifests"],
            "sleeve_run_binding": prereg_sleeve_binding(),
        },
        "curve_recovery": curve_recovery,
        "sleeve_relative_metrics": {
            "static_equal": control_relative,
            "conditional_equal": _relative_metrics_for_blend(
                runs["conditional_equal|full|2x"],
                runs["conditional_equal|recent|2x"],
                runs["conditional_equal|validation|2x"],
                hs300,
                equal_weight,
            ),
        },
        "blend_table": blend_table,
        "blend_relative_metrics": blend_relative,
        "selection": {
            "selection_policy": "train_select_validation_confirm",
            "selection_rule": {
                "selection_window": "train",
                "selection_cost": "2x",
                "metric": "excess_sharpe_desc",
                "tie_breaker": "annual_excess_hs300_desc",
                "bh_fdr_filter_used": False,
                "validation_used_for_selection": False,
                "recent_used_for_selection": False,
                "full_used_for_selection": False,
            },
            "grid_size": len(train_points),
            "selected_parameter": selected_w_label,
            "selected_blend_weight": selected_w,
            "ranked": [
                {
                    "parameter": point["parameter"],
                    "train_excess_sharpe": point["train_excess_sharpe"],
                    "train_annual_excess": point["train_annual_excess"],
                    "validation_excess_annual": point["validation_excess_annual"],
                    "recent_excess_annual": point["recent_excess_annual"],
                    "full_excess_annual": point["full_excess_annual"],
                }
                for point in ranked
            ],
        },
        "bh_fdr": bh_fdr,
        "standard_parameter_mc_diagnostic": parameter_mc_diagnostic,
        "beta_alpha_validation": {
            "selected": selected_beta_alpha,
            "by_weight": blend_beta_alpha,
        },
        "monthly_validation_excess": {
            "selected_weight": selected_w_label,
            "rows": monthly_rows,
            "subperiod_2025_08_09": subperiod_rows,
        },
        "gate": gate,
        "standard_validation": standard_validation,
        "parameter_mc": parameter_mc,
        "known_limits": _known_limits(),
        "output_policy": _output_policy(),
    }
    negative = [
        "R642A 不改变 R630 的 rejected 结论；混合是诊断模拟，不产生可晋升组合。",
        "18 条 sleeve 曲线由冻结 config + prepared matrix 内存重建并经 curve_sha256 校验；混合无独立 run。",
        "固定当前成分池有幸存者偏差；beta/alpha 与逐月对照为历史条件描述。",
    ]
    source_hashes: list[str] = []
    source_hashes.extend(source["hashes"].values())
    source_hashes.extend(
        str(row["manifest_sha256"]) for row in source["expected_runs"].values()
    )
    source_hashes.extend(
        str(row["curve_sha256"]) for row in source["expected_runs"].values()
    )
    payload = {
        "schema_version": 1,
        "research_id": "R642A",
        "research_type": RESEARCH_TYPE,
        "runner": constants["runner"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": source_hashes,
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": _output_policy(),
    }
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = _publish_with_retry(
        result=envelope,
        markdown=_render_markdown(payload),
        attachments=[(name, raw) for name, raw in attachment_bytes.items()],
    )
    return {**payload, "published": published.__dict__}


def prereg_sleeve_binding() -> dict[str, Any]:
    source = _load_source()
    return {
        "run_count": 18,
        "runs": [
            {
                "key": key,
                "run_id": row["run_id"],
                "manifest_path": row["manifest_path"],
                "manifest_sha256": row["manifest_sha256"],
                "curve_sha256": row["curve_sha256"],
            }
            for key, row in source["expected_runs"].items()
        ],
    }


# ---------------------------------------------------------------------------
# 发布
# ---------------------------------------------------------------------------


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str, attachments: list[tuple[str, bytes]]) -> Any:
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r642_dual_sleeve_blend_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R642A: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _render_markdown(payload: dict[str, Any]) -> str:
    gate = payload["gate_results"]
    metrics = payload["metrics"]
    selection = metrics["selection"]
    lines: list[str] = []
    lines.append("# R642A 双 sleeve 固定权重混合结果（R642 披露修复延续）")
    lines.append("")
    lines.append(f"- 结论：`{payload['conclusion']}`")
    lines.append(f"- 选中混合权重：`w={selection['selected_blend_weight']}`（{selection['selected_parameter']}）")
    lines.append(f"- 18 条 sleeve 曲线 curve_sha256 核对：`{metrics['curve_recovery']['all_curve_hashes_match']}`")
    lines.append("")
    lines.append("## 14 条 gate")
    lines.append("")
    for row in gate["table"]:
        lines.append(f"- `{row['check']}`：{row['display']} — {row['gap']}")
    lines.append("")
    lines.append("## 各 w 窗口相对指标")
    lines.append("")
    lines.append("| w | full 超额 | validation 超额 | recent 超额 | excess Sharpe |")
    lines.append("|---|---|---|---|---|")
    for w_label, rel in metrics["blend_relative_metrics"].items():
        lines.append(
            f"| {w_label} | {rel['excess_hs300_annual']:+.2%} | "
            f"{rel['validation_excess_hs300_annual']:+.2%} | "
            f"{rel['excess_hs300_recent']:+.2%} | {rel['excess_sharpe']} |"
        )
    lines.append("")
    lines.append("## 每 w 的 validation beta/alpha（NW20）")
    lines.append("")
    lines.append("| w | beta_excess | beta_t | alpha_annualized | alpha_cumulative | alpha_t |")
    lines.append("|---|---|---|---|---|---|")
    for w_label, ba in metrics["beta_alpha_validation"]["by_weight"].items():
        lines.append(
            f"| {w_label} | {ba.get('beta')} | {ba.get('beta_newey_west_t')} | "
            f"{ba.get('alpha_annualized')} | {ba.get('alpha_cumulative')} | {ba.get('alpha_newey_west_t')} |"
        )
    lines.append("")
    lines.append("## 选中 w 的 validation 逐月超额对照")
    lines.append("")
    lines.append("| 月份 | 混合超额 | static13 超额 | conditional 超额 | 混合-static |")
    lines.append("|---|---|---|---|---|")
    for row in metrics["monthly_validation_excess"]["rows"]:
        lines.append(
            f"| {row['year']}-{int(row['month']):02d} | {row['blend_excess_hs300']:+.2%} | "
            f"{row['static_excess_hs300']:+.2%} | {row['conditional_excess_hs300']:+.2%} | "
            f"{row['blend_minus_static']:+.2%} |"
        )
    lines.append("")
    lines.append("## 2025-08/09 改善披露")
    lines.append("")
    for row in metrics["monthly_validation_excess"]["subperiod_2025_08_09"]:
        lines.append(
            f"- {row['year']}-{int(row['month']):02d}：混合超额 {row['blend_excess_hs300']:+.2%}，"
            f"static13 {row['static_excess_hs300']:+.2%}，conditional {row['conditional_excess_hs300']:+.2%}，"
            f"混合-static {row['blend_minus_static']:+.2%}，混合-conditional {row['blend_minus_conditional']:+.2%}。"
        )
    lines.append("")
    lines.append("## BH-FDR（3 点，train 2x 混合日超额 NW20）")
    lines.append("")
    for param, q in metrics["bh_fdr"]["q_values"].items():
        lines.append(f"- {param}：q={q}")
    lines.append("")
    lines.append("## 已知限制")
    lines.append("")
    for limit in payload["known_limits"]:
        lines.append(f"- {limit}")
    lines.append("")
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R642A",
        "round": "R642A",
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "runtime_structural_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "output_policy": _output_policy(),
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
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R642 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R642A failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    published = payload["published"]
    print(
        json.dumps(
            {
                "research_id": "R642A",
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": published["result_sha256"],
                "markdown_sha256": published["markdown_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "selected_weight": payload["metrics"]["selection"]["selected_blend_weight"],
                "gate_checks": payload["gate_results"]["checks"],
                "failed": payload["gate_results"]["failed"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
