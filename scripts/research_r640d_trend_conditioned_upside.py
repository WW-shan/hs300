#!/usr/bin/env python3
"""R640D: R640/R640A/R640B attempts 与 R640C 表格修复后的继续研究（指数趋势条件化上行参与）。

纯历史 `diagnostic_simulation`。固定 R630 的当前 283 成分池与 static13
`core_score` 评分，不碰因子；按 R578/R576 的 `market_trend_score` T-1 序列
（原始量纲 0-100，训练窗 z 标准化）逐日切换两档执行参数：

* 趋势强（z_t >= T）：upside 档 top_rank ∈ {40,60}、entry_score=60、industry_cap=6；
* 非趋势（z_t < T）：defensive 档 top_rank=20、entry_score=70、industry_cap=3。

网格 T ∈ {0.0, 0.5, 1.0} × upside top_rank ∈ {40, 60}，共 6 点。train 选点，
validation 确认，recent/full 披露；14 条 gate 原样冻结。不采集、不同步、
不定时、不联网、不生成订单或 active version。

引擎支持性说明：`StrategyBacktestConfig` 的 params/overrides 是整段静态的，
项目没有原生 per-day 参数调度；`regime_filter` 只按日过滤入场日期，不能切换
top_rank/entry_score/industry_cap。R640A 使用项目 matrix-native strategy 扩展点：
runner 内的 `RegimeConditionalFactorRankMatrixStrategy` 在一次连续
`run_with_evidence` 内按日生成 entry 信号（等价的逐日执行参数切换），
因此没有分段拼接、没有跨段持仓处理问题。该适配器在相同静态参数下与
`FactorRankResearchMatrixStrategy` 的 entry/exit/score 逐位一致（run 前自检）。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import random
import statistics
import sys
import tempfile
import time
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.backtest.matrix import (  # noqa: E402
    MatrixPipelineConfig,
    MatrixStrategyPipeline,
    build_matrix_score,
    build_pipeline_filter_mask,
    make_signal_matrix,
)
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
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
from app.strategy.research.factor_rank_research import (  # noqa: E402
    FactorRankResearchMatrixStrategy,
    _bounded_float,
    _limit_industry_count,
    _limit_top_rank,
    _validated_directions,
    _validated_scoring,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r640d_trend_conditioned_upside_preregistration.json"
)

RESEARCH_ID = Path(RESEARCH_PREREGISTRATION).stem.split("_")[0].upper()
RUNNER = "scripts/" + Path(__file__).name

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r640d_trend_conditioned_upside_result.json"
MARKDOWN = RESEARCH / "r640d_trend_conditioned_upside_result.md"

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

R601_PREREG = RESEARCH / "r601_r578_parameter_grid_preregistration.json"
R601_RESULT = RESEARCH / "r601_r578_parameter_grid_result.json"
R601_MARKDOWN = RESEARCH / "r601_r578_parameter_grid_result.md"
R601_RUNNER = ROOT / "scripts" / "research_r601_r578_parameter_grid.py"

R630_PREREG = RESEARCH / "r630_fixed_current_universe_evaluation_preregistration.json"
R630_RESULT = RESEARCH / "r630_fixed_current_universe_evaluation_result.json"
R630_MARKDOWN = RESEARCH / "r630_fixed_current_universe_evaluation_result.md"
R630_RUNNER = ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py"

R637A_PREREG = RESEARCH / "r637a_validation_failure_attribution_preregistration.json"
R637A_RESULT = RESEARCH / "r637a_validation_failure_attribution_result.json"
R637A_MARKDOWN = RESEARCH / "r637a_validation_failure_attribution_result.md"
R637A_RUNNER = ROOT / "scripts" / "research_r637a_validation_failure_attribution.py"

R640_PREREG = RESEARCH / "r640_trend_conditioned_upside_preregistration.json"
R640_RUNNER = ROOT / "scripts" / "research_r640_trend_conditioned_upside.py"
R640_ATTEMPT1 = RESEARCH / "r640_attempt1_failure.json"
R640A_PREREG = RESEARCH / "r640a_trend_conditioned_upside_preregistration.json"
R640A_RUNNER = ROOT / "scripts" / "research_r640a_trend_conditioned_upside.py"
R640A_ATTEMPT1 = RESEARCH / "r640a_attempt1_failure.json"
R640B_PREREG = RESEARCH / "r640b_trend_conditioned_upside_preregistration.json"
R640B_RUNNER = ROOT / "scripts" / "research_r640b_trend_conditioned_upside.py"
R640B_ATTEMPT1 = RESEARCH / "r640b_attempt1_failure.json"
R640C_PREREG = RESEARCH / "r640c_trend_conditioned_upside_preregistration.json"
R640C_RESULT = RESEARCH / "r640c_trend_conditioned_upside_result.json"
R640C_MARKDOWN = RESEARCH / "r640c_trend_conditioned_upside_result.md"
R640C_RUNNER = ROOT / "scripts" / "research_r640c_trend_conditioned_upside.py"

R630_RESULT_SHA256 = "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b"
R637A_RESULT_SHA256 = "5c76e5d883e4de915225e807ddeaa192918bfa3a9c9a01f50b17443e245e773f"

# R630/R578 windows.
START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS_BY_WINDOW: dict[str, tuple[str, ...]] = {
    "full": ("2x", "3x", "5x"),
    "train": ("2x", "3x"),
    "validation": ("2x", "3x"),
    "recent": ("2x", "3x"),
}

THRESHOLDS = (0.0, 0.5, 1.0)
UPSIDE_TOP_RANKS = (40, 60)
DEFENSIVE = {"top_rank": 20, "entry_score": 70, "industry_cap": 3}
FIXED_EXECUTION = {
    "max_positions": 10,
    "max_hold_days": 60,
    "stop_loss": -0.12,
    "trailing_stop": None,
    "exit_score": 40,
    "position_sizing": "equal",
    "matching": "open_t+1",
    "leverage": "none",
    "max_exposure_pct": 1.0,
}

POINTS: tuple[dict[str, Any], ...] = tuple(
    {
        "parameter": f"t{str(threshold).replace('.', 'p')}_r{rank}",
        "order": order,
        "threshold": float(threshold),
        "upside_top_rank": int(rank),
        "upside": {
            "top_rank": int(rank),
            "entry_score": 60,
            "industry_cap": 6,
        },
        "defensive": dict(DEFENSIVE),
    }
    for order, (threshold, rank) in enumerate(
        (t, r) for t in THRESHOLDS for r in UPSIDE_TOP_RANKS
    )
)
EXPECTED_POINT_RUN_COUNT = len(POINTS) * sum(len(v) for v in COSTS_BY_WINDOW.values())
EXPECTED_CONTROL_RUN_COUNT = sum(len(v) for v in COSTS_BY_WINDOW.values())
EXPECTED_RUN_COUNT = EXPECTED_POINT_RUN_COUNT + EXPECTED_CONTROL_RUN_COUNT
assert EXPECTED_POINT_RUN_COUNT == 54
assert EXPECTED_CONTROL_RUN_COUNT == 9
assert EXPECTED_RUN_COUNT == 63

SUBPERIODS: tuple[tuple[str, date, date], ...] = (
    ("2022H2", date(2022, 6, 30), date(2022, 12, 31)),
    ("2023", date(2022, 12, 31), date(2023, 12, 31)),
    ("2024", date(2023, 12, 31), date(2024, 12, 31)),
    ("2025", date(2024, 12, 31), date(2025, 12, 31)),
    ("2026YTD", date(2025, 12, 31), END),
)

# R578/R630 原始 15 个 gate 字段（14 条 admission check）。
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

BOOTSTRAP_BLOCK = 20
BOOTSTRAP_PATHS = 2000
NW_LAG = 20
BH_Q_MAX = 0.20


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


R630 = _load_module("research_r630_fixed_current_universe_evaluation")
R578 = _load_module("research_r578_macro_gated_portfolio")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")
R533 = _load_module("research_r533_core_formal_portfolio")
R601 = _load_module("research_r601_r578_parameter_grid")
R637A = _load_module("research_r637a_validation_failure_attribution")
R576 = _load_module("research_r576_macro_conditional_ic")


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


def _runtime_binding() -> dict[str, Any]:
    from app.backtest.evidence import runtime_version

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


def _source_binding(root: Path = ROOT) -> dict[str, Any]:
    items = {
        "r578": (R578_PREREG, R578_RESULT, R578_MARKDOWN, R578_RUNNER),
        "r601": (R601_PREREG, R601_RESULT, R601_MARKDOWN, R601_RUNNER),
        "r630": (R630_PREREG, R630_RESULT, R630_MARKDOWN, R630_RUNNER),
        "r637a": (R637A_PREREG, R637A_RESULT, R637A_MARKDOWN, R637A_RUNNER),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in items.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    if out["r630"]["result_sha256"] != R630_RESULT_SHA256:
        raise RuntimeError("R630 result hash changed")
    if out["r637a"]["result_sha256"] != R637A_RESULT_SHA256:
        raise RuntimeError("R637A result hash changed")
    out["r640_attempt1_failure"] = {
        "preregistration_sha256": verify_sidecar(R640_PREREG),
        "attempt1_failure_sha256": verify_sidecar(R640_ATTEMPT1),
        "runner_sha256": sha256(R640_RUNNER),
    }
    out["r640a_attempt1_failure"] = {
        "preregistration_sha256": verify_sidecar(R640A_PREREG),
        "attempt1_failure_sha256": verify_sidecar(R640A_ATTEMPT1),
        "runner_sha256": sha256(R640A_RUNNER),
    }
    out["r640b_attempt1_failure"] = {
        "preregistration_sha256": verify_sidecar(R640B_PREREG),
        "attempt1_failure_sha256": verify_sidecar(R640B_ATTEMPT1),
        "runner_sha256": sha256(R640B_RUNNER),
    }
    out["r640c_published"] = {
        "preregistration_sha256": verify_sidecar(R640C_PREREG),
        "result_sha256": verify_sidecar(R640C_RESULT),
        "markdown_sha256": verify_sidecar(R640C_MARKDOWN),
        "runner_sha256": sha256(R640C_RUNNER),
    }
    return out


def _trend_state_binding(root: Path, prepared_by_window: dict[str, Any]) -> dict[str, Any]:
    """R578/R576 T-1 market_trend_score series + frozen train-window z mapping.

    R578 的 state_frame 只做两件事：先按 macro 自身日期 shift(1) 得到 T-1 可用值，
    再用 train 窗口的中位数分 high/low。原始 market_trend_score 是 0-100 的
    regime_builder.trend_score（不是 z）。R640A 的 T 网格是 z 口径，因此在同一
    T-1 序列上定义训练窗 z：z_t = (state_value_t - mean_train) / std_train。
    mu/sigma 只在 train 窗口拟合，validation/recent/full 全部复用，不重估。
    """
    from app.factor_research.extended_parameter_data import load_existing_market_factors

    macro = load_existing_market_factors(
        Path(root) / "data", {"market_trend_score": "market_trend_score"}
    )
    required = {"date", "market_trend_score"}
    if not required.issubset(macro.columns):
        raise RuntimeError(f"market_trend_score macro frame missing columns: {sorted(required - set(macro.columns))}")
    if macro["market_trend_score"].null_count() != 0:
        raise RuntimeError("market_trend_score has null values in v3 source")
    state = R576.state_frame(
        macro, "market_trend_score", start=START, train_end=TRAIN_END
    )
    if state.height == 0 or "_state_value" not in state.columns:
        raise RuntimeError("R576 state_frame returned empty")
    train_values = state.filter(
        (pl.col("date") >= START) & (pl.col("date") <= TRAIN_END)
    )["_state_value"].drop_nulls()
    if train_values.len() < 100:
        raise RuntimeError("market_trend_score train state values too short")
    mean_train = float(train_values.mean())
    std_train = float(train_values.std())
    if not math.isfinite(mean_train) or not math.isfinite(std_train) or std_train <= 0:
        raise RuntimeError("market_trend_score train standardization invalid")
    raw_values = macro["market_trend_score"].cast(pl.Float64)
    raw_min = float(raw_values.min())
    raw_max = float(raw_values.max())
    if raw_min < -1e-12 or raw_max > 100.0 + 1e-12:
        raise RuntimeError(f"market_trend_score raw scale changed: [{raw_min}, {raw_max}]")

    # 完整序列（date, raw）哈希：用于冻结实际读取到的 macro 字节值。
    series_rows = [
        [str(row["date"]), round(float(row["market_trend_score"]), 10)]
        for row in macro.sort("date").iter_rows(named=True)
    ]
    series_sha256 = _canonical_sha256(series_rows)

    working = state.with_columns(
        ((pl.col("_state_value") - mean_train) / std_train).alias("_z")
    )
    thresholds: dict[str, Any] = {}
    for threshold in THRESHOLDS:
        threshold_key = str(float(threshold))
        strong_rows = working.filter(
            pl.col("_z").is_not_null() & (pl.col("_z") >= float(threshold))
        ).sort("date")
        strong_dates = [str(value)[:10] for value in strong_rows["date"].to_list()]
        day_counts: dict[str, dict[str, Any]] = {}
        for window, prepared in prepared_by_window.items():
            window_start, window_end = WINDOWS[window]
            labels = [
                str(value)[:10]
                for value in prepared.market_data.timestamp_labels
                if window_start <= date.fromisoformat(str(value)[:10]) <= window_end
            ]
            state_by_date = {
                str(row["date"])[:10]: row["_z"]
                for row in working.select("date", "_z").iter_rows(named=True)
            }
            strong = 0
            defensive = 0
            missing = 0
            for label in labels:
                z_value = state_by_date.get(label)
                if z_value is None:
                    missing += 1
                    defensive += 1
                elif float(z_value) >= float(threshold):
                    strong += 1
                else:
                    defensive += 1
            day_counts[window] = {
                "total": len(labels),
                "strong": strong,
                "defensive": defensive,
                "missing": missing,
                "strong_fraction": round(strong / len(labels), 10) if labels else None,
            }
        z_values = [
            float(value)
            for value in working.filter(pl.col("_z").is_not_null())["_z"].to_list()
        ]
        thresholds[threshold_key] = {
            "threshold_z": float(threshold),
            "strong_dates": strong_dates,
            "strong_dates_count": len(strong_dates),
            "strong_dates_sha256": _text_list_sha256(strong_dates),
            "z_min": round(min(z_values), 10) if z_values else None,
            "z_max": round(max(z_values), 10) if z_values else None,
            "z_mean": round(float(statistics.mean(z_values)), 10) if z_values else None,
            "day_counts": day_counts,
        }
    definition = {
        "source": {
            "path": V3_TIMESERIES.relative_to(ROOT).as_posix(),
            "tree_sha256": tree_hash(V3_TIMESERIES)["sha256"],
            "field": "market_trend_score",
            "upstream": "data/regime_history/part.parquet trend_score via build_alt_factor_data._regime_extra_daily；regime_builder trend 维度为 0-100 分数",
        },
        "raw_scale": {
            "min": raw_min,
            "max": raw_max,
            "mean": round(float(raw_values.mean()), 10),
            "std": round(float(raw_values.std()), 10),
            "unit": "0-100 score, not z",
        },
        "r578_state_frame": {
            "function": "research_r576_macro_conditional_ic.state_frame",
            "availability": "macro value shifted by 1 own-date row before use (T-1)",
            "r578_threshold_raw_train_median": round(float(train_values.median()), 10),
            "r578_high_definition": "_state_value > train_median",
        },
        "r640d_z_standardization": {
            "formula": "z_t = (state_value_t - mean_train) / std_train; state_value_t is the T-1 shifted raw score",
            "mean_train": round(mean_train, 12),
            "std_train": round(std_train, 12),
            "fit_window": {"start": str(START), "end": str(TRAIN_END), "observations": train_values.len()},
            "refit_in_validation_recent_full": False,
            "missing_policy": "missing z -> defensive arm (fail-closed)",
        },
        "threshold_meaning": {
            "0.0": "z >= 0.0（训练窗均值以上）为趋势强",
            "0.5": "z >= +0.5σ 为趋势强",
            "1.0": "z >= +1.0σ 为趋势强",
        },
        "series_sha256": series_sha256,
        "thresholds": thresholds,
    }
    definition["definition_sha256"] = _canonical_sha256(definition)
    return definition


def _load_fixed(root: Path = ROOT) -> dict[str, Any]:
    loaded = R630._load_fixed_panel_and_prepared(root)
    loaded["trend_state"] = _trend_state_binding(root, loaded["prepared_by_window"])
    loaded["runtime_code_binding"] = _runtime_binding()
    return loaded


def _snapshot_binding(
    root: Path, universe: dict[str, Any], prepared_matrix: dict[str, Any], trend_state: dict[str, Any]
) -> dict[str, Any]:
    snapshot = R630._snapshot_binding(root, universe, prepared_matrix)
    snapshot["market_trend_score"] = trend_state
    snapshot["market_trend_score_source_tree"] = trend_state["source"]["tree_sha256"]
    snapshot["market_trend_score_series_sha256"] = trend_state["series_sha256"]
    snapshot["market_trend_score_definition_sha256"] = trend_state["definition_sha256"]
    for threshold, item in trend_state["thresholds"].items():
        key = f"market_trend_score_strong_dates_{threshold.replace('.', '_')}"
        snapshot[key] = item["strong_dates_sha256"]
    return snapshot


class RegimeConditionalFactorRankMatrixStrategy(FactorRankResearchMatrixStrategy):
    """Matrix-native adapter：按日选择 top_rank / entry_score / industry_cap。

    这复用 `FactorRankResearchMatrixStrategy` 的 score 构造、
    `_limit_top_rank` 和 `_limit_industry_count` 语义，只在每个 time_id
    选择不同的执行参数。静态参数下与原生策略逐位一致（见
    `_adapter_static_equivalence`）。它不是 backend 修改，也不是分段拼接：
    单次连续回测、连续持仓、连续 equity curve。
    """

    def __init__(self) -> None:
        super().__init__()

    def compute_signals(self, market, params: dict) -> Any:
        scoring = _validated_scoring(params.get("scoring"))
        directions = _validated_directions(params.get("directions"), scoring)
        exit_score = _bounded_float(params.get("exit_score", 40.0), "exit_score")
        rules = params.get("regime_rules")
        if not isinstance(rules, dict):
            raise ValueError("regime_rules must be a mapping")
        upside = rules.get("upside")
        defensive = rules.get("defensive")
        strong_dates = rules.get("strong_dates")
        if not isinstance(upside, dict) or not isinstance(defensive, dict):
            raise ValueError("regime_rules requires upside and defensive mappings")
        if not isinstance(strong_dates, list):
            raise ValueError("regime_rules.strong_dates must be a list")
        for label, arm in (("upside", upside), ("defensive", defensive)):
            entry_score = _bounded_float(arm.get("entry_score"), f"{label}.entry_score")
            top_rank = int(arm.get("top_rank"))
            cap = int(arm.get("industry_cap"))
            if not 1 <= top_rank <= 100:
                raise ValueError(f"{label}.top_rank must be between 1 and 100")
            if cap < 0:
                raise ValueError(f"{label}.industry_cap must be non-negative")
            if exit_score > entry_score:
                raise ValueError(f"{label}: exit_score must not exceed entry_score")
        industry_by_symbol = params.get("industry_by_symbol") or {}
        if not isinstance(industry_by_symbol, dict):
            raise ValueError("industry_by_symbol must be a mapping")
        basic_filter = rules.get("basic_filter")
        if not isinstance(basic_filter, dict):
            raise ValueError("regime_rules.basic_filter must be a mapping")
        basic_mask = build_pipeline_filter_mask(
            market,
            MatrixPipelineConfig(
                basic_filter=basic_filter,
                scoring=scoring,
                order_by="score",
                descending=True,
                scoring_directions=directions,
                industry_by_symbol=industry_by_symbol,
                max_industry_positions=0,
            ),
        )

        universe = np.isfinite(market.close)
        score = build_matrix_score(
            market,
            universe,
            scoring,
            "score",
            True,
            fallback=np.zeros(market.shape, dtype=np.float32),
            directions=directions,
        )
        labels = [str(value)[:10] for value in market.timestamp_labels]
        strong = set(str(value)[:10] for value in strong_dates)
        entry = np.zeros(market.shape, dtype=bool)
        for time_id, day in enumerate(labels):
            arm = upside if day in strong else defensive
            entry_score = float(arm["entry_score"])
            top_rank = int(arm["top_rank"])
            industry_cap = int(arm["industry_cap"])
            eligible = universe[time_id] & (score[time_id] >= np.float32(entry_score))
            eligible = _limit_top_rank(
                eligible[None, :], score[time_id : time_id + 1], top_rank
            )[0]
            # 原生 factor_rank_research 的 industry cap 在 strategy 内先执行一次，
            # pipeline 再在 basic filter 之后执行一次（同 cap 二次过滤是幂等的，
            # 但顺序影响被 basic filter 剔除的名字是否先占行业名额）。逐日适配器
            # 必须逐位复刻这个顺序。
            if industry_by_symbol and industry_cap > 0:
                eligible = _limit_industry_count(
                    eligible[None, :],
                    score[time_id : time_id + 1],
                    market.symbols,
                    industry_by_symbol,
                    industry_cap,
                )[0]
            eligible &= basic_mask[time_id]
            if industry_by_symbol and industry_cap > 0:
                eligible = _limit_industry_count(
                    eligible[None, :],
                    score[time_id : time_id + 1],
                    market.symbols,
                    industry_by_symbol,
                    industry_cap,
                )[0]
            entry[time_id] = eligible
        exit_ = universe & (score <= np.float32(exit_score))
        return make_signal_matrix(
            market.shape,
            entry=entry.astype(np.uint8),
            exit=exit_.astype(np.uint8),
            score=score,
            entry_signal_code=np.where(entry, 0, -1).astype(np.int16),
            exit_signal_code=np.where(exit_, 0, -1).astype(np.int16),
            entry_signal_ids=("signal_factor_rank_entry",),
            exit_signal_ids=("signal_factor_rank_exit",),
        )


def _adapter_static_equivalence(loaded: dict[str, Any]) -> dict[str, Any]:
    """Prove the adapter reproduces the native static strategy bit-for-bit."""
    prepared = loaded["prepared_by_window"]["train"]
    market = prepared.market_data
    industries = loaded["runtime_fixed"]["industries"]
    basic_filter = dict(loaded["service"].strategy_engine.get("factor_rank_research").basic_filter)
    params = {
        "scoring": {"core_score": 1.0},
        "directions": {"core_score": "high"},
        "entry_score": 70.0,
        "exit_score": 40.0,
        "top_rank": 20,
        "industry_by_symbol": industries,
        "max_industry_positions": 3,
    }
    native = FactorRankResearchMatrixStrategy()
    native_signals = native.compute_signals(market, params)
    adapter_params = {
        **params,
        "max_industry_positions": 0,
        "regime_rules": {
            "strong_dates": [],
            "upside": dict(DEFENSIVE),
            "defensive": dict(DEFENSIVE),
            "basic_filter": basic_filter,
        },
    }
    adapter_signals = RegimeConditionalFactorRankMatrixStrategy().compute_signals(
        market, adapter_params
    )
    native_pipeline = MatrixStrategyPipeline().run(
        native,
        market,
        params,
        MatrixPipelineConfig(
            basic_filter=basic_filter,
            scoring={"core_score": 1.0},
            order_by="score",
            descending=True,
            scoring_directions={"core_score": "high"},
            industry_by_symbol=industries,
            max_industry_positions=3,
        ),
    )
    adapter_pipeline = MatrixStrategyPipeline().run(
        RegimeConditionalFactorRankMatrixStrategy(),
        market,
        adapter_params,
        MatrixPipelineConfig(
            basic_filter=basic_filter,
            scoring={"core_score": 1.0},
            order_by="score",
            descending=True,
            scoring_directions={"core_score": "high"},
            industry_by_symbol=industries,
            max_industry_positions=0,
        ),
    )
    result = {
        "comparison_level": "final MatrixStrategyPipeline signal matrix consumed by the simulator",
        "raw_strategy_entry_equal": np.array_equal(native_signals.entry, adapter_signals.entry),
        "raw_strategy_entry_note": (
            "raw strategy entry differs because the adapter pre-applies the basic filter and the "
            "second industry cap that native factor_rank_research leaves to the pipeline; the "
            "operative final pipeline entry is compared separately"
        ),
        "exit_equal": np.array_equal(native_signals.exit, adapter_signals.exit),
        "score_equal": np.array_equal(native_signals.score, adapter_signals.score),
        "pipeline_entry_equal": np.array_equal(native_pipeline.entry, adapter_pipeline.entry),
        "pipeline_exit_equal": np.array_equal(native_pipeline.exit, adapter_pipeline.exit),
        "native_raw_entry_count": int(native_signals.entry.sum()),
        "adapter_raw_entry_count": int(adapter_signals.entry.sum()),
        "native_pipeline_entry_count": int(native_pipeline.entry.sum()),
        "adapter_pipeline_entry_count": int(adapter_pipeline.entry.sum()),
        "operational_equivalence": bool(
            np.array_equal(native_pipeline.entry, adapter_pipeline.entry)
            and np.array_equal(native_pipeline.exit, adapter_pipeline.exit)
        ),
    }
    if not all(
        result[key]
        for key in (
            "exit_equal",
            "score_equal",
            "pipeline_entry_equal",
            "pipeline_exit_equal",
        )
    ):
        raise RuntimeError(f"R640 adapter static equivalence failed: {result}")
    return result


def _points_document() -> list[dict[str, Any]]:
    return [
        {
            "parameter": point["parameter"],
            "order": point["order"],
            "threshold": point["threshold"],
            "threshold_meaning": f"market_trend_score z >= {point['threshold']}",
            "upside": dict(point["upside"]),
            "defensive": dict(point["defensive"]),
            "fixed": dict(FIXED_EXECUTION),
        }
        for point in POINTS
    ]


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在 R630 固定当前 283 成分池与 static13 core_score 上，"
            "用 R578/R576 的 market_trend_score T-1 状态按日切换执行参数"
            "（趋势强：top_rank 40/60、entry_score 60、industry_cap 6；"
            "非趋势：top_rank 20、entry_score 70、industry_cap 3），"
            "能否修复 validation 的 beta 拖累而不破坏 train/recent？"
        ),
        "hypothesis": (
            "R637A 证明 validation 负超额约 73.5% 来自防御型低 beta；"
            "若趋势强时放宽选股约束能提高上行参与和 beta，且非趋势时保持防御，"
            "则 validation 超额应改善；但 top_rank/entry 放宽不等于增加持仓数，"
            "max_positions 仍为 10，因此也可能只增加换手而不提高 beta。"
            "无论结果如何都只是固定当前成分池上的 diagnostic_simulation。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "costs": {window: list(costs) for window, costs in COSTS_BY_WINDOW.items()},
        "score": {
            "source": "R630 static_equal core_score",
            "construction": "13 因子 rank percentile 等权均值",
            "score_field": "core_score",
            "macro_gating": False,
            "factor_changes": [],
        },
        "trend_model": {
            "variable": "market_trend_score",
            "source": "data/ext_data/alt_hs300_v3_2026_12_02/timeseries (field market_trend_score)",
            "r578_definition": "research_r576_macro_conditional_ic.state_frame: shift(1) + train median high/low",
            "raw_scale": "0-100 score (regime_builder trend dimension), not z",
            "r640d_transform": "train-window z of the T-1 shifted raw series: z_t=(value_{t-1}-mean_train)/std_train",
            "fit_window": "train 2022-05-05..2024-12-31; no refit in validation/recent/full",
            "thresholds_z": list(THRESHOLDS),
            "missing_policy": "missing z -> defensive",
        },
        "grid": {
            "thresholds": list(THRESHOLDS),
            "upside_top_ranks": list(UPSIDE_TOP_RANKS),
            "points": _points_document(),
            "requested_grid_size": len(POINTS),
            "valid_grid_size": len(POINTS),
        },
        "fixed_execution": dict(FIXED_EXECUTION),
        "selection_policy": {
            "selection_window": "train",
            "selection_cost": "2x",
            "selection_metric": "train_2x_excess_sharpe_desc",
            "tie_breaker": "train_2x_annual_excess_hs300_desc",
            "final_tie_breaker": "grid_order_asc",
            "recent_used_for_selection": False,
            "validation_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_role": "multiplicity_adjusted_train_significance_diagnostic",
            "bh_fdr_filter_used_for_selection": False,
        },
        "statistics": {
            "incremental_series": "daily point 2x return minus R630 static13 control 2x return, aligned by date",
            "newey_west_lag": NW_LAG,
            "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_6_valid_grid_points",
            "bh_q_max_reported": BH_Q_MAX,
            "bootstrap_block": BOOTSTRAP_BLOCK,
            "bootstrap_paths": BOOTSTRAP_PATHS,
        },
        "execution": {
            "matching": "open_t+1",
            "max_positions": 10,
            "max_hold_days": 60,
            "industry_cap": "defensive 3 / upside 6",
            "stop_loss": -0.12,
            "trailing_stop": None,
            "position_sizing": "equal",
            "entry_score": "defensive 70 / upside 60",
            "exit_score": 40,
            "top_rank": "defensive 20 / upside 40 or 60",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "initial_capital": 1_000_000.0,
            "benchmark": "hs300_index_000300_sh",
            "secondary_benchmark": "fixed_pool_equal_weight",
            "excess_definition": "annualize(strategy total return - benchmark total return), matching R578/R554/R630 arithmetic excess",
        },
        "engine_support": {
            "native_per_day_execution_params": False,
            "native_mechanism": "StrategyBacktestConfig params/overrides are static for the whole run; regime_filter only gates entry dates",
            "r640d_implementation": "research-only matrix-native strategy adapter computes per-day entry/exit masks inside one continuous run_with_evidence",
            "equity_curve_stitching": False,
            "cross_segment_position_handling": "not applicable (single continuous run)",
            "adapter_static_equivalence_required": True,
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "R640A 是纯历史固定当前成分池 diagnostic_simulation 参数网格，不产生新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "required": True,
                "status": "complete",
                "selection_policy": "train_select_validation_confirm",
                "grid_size": len(POINTS),
                "recent_used_for_selection": False,
                "selection_metric": "train_2x_excess_sharpe_desc",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _known_limits() -> list[str]:
    return [
        "R640A 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
        "R640 attempt1 在 63 个 run 已完成后因 runner 内一个 points 计数断言（sum(len(window-dict)) != 6）失败；该断言不触碰任何回测字节或收益。R640A 仅修复该 runner 断言并重跑同一冻结设计，R640 preregistration 与 attempt1 证据保持不可变。",
        "R640A attempt1 在 63 个 run 已完成后因 Markdown 渲染读取旧键 entry_equal（已改名为 raw_strategy_entry_equal）失败；失败发生在结果发布前，未改动任何结果字节。R640B 仅修复该发布层键名并重跑同一冻结设计，R640/R640A 的 preregistration、attempt1 与 runner 证据保持不可变。",
        "R640B attempt1 在 63 个 run 已完成后因 Markdown 渲染把 recent 成本字典当作单行读取（row['recent']['metrics']）失败；失败发生在结果发布前，未改动任何结果字节。R640C 仅修复该发布层访问并重跑同一冻结设计，R640/R640A/R640B 的 preregistration、attempt1 与 runner 证据保持不可变。",
        "R640C 已发布 rejected 结果，但其 metrics.grid_table 在 train/validation 3x 行误用了 row[window]（2x 行），导致该表这两列重复 2x；gate 与 points 内的 train_3x/validation_3x 数值是正确的，run 证据本身未受影响。R640D 只修复该发布层表格访问并重跑同一冻结设计，R640C 的 preregistration/result/markdown/runner 字节保持不可变。",
        "固定池严格复用 R630 build_fixed_universe：current_members.json 300 只按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 筛出 283 只；symbol hash 必须为 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。",
        "评分严格只用 R630 static_equal 的 core_score（13 因子 rank percentile 等权均值），不读取 conditional score，不改变任何因子方向或权重。",
        "market_trend_score 原始量纲是 0-100 regime score（不是 z）。R640A 的 T ∈ {0.0,0.5,1.0} 定义为训练窗 T-1 值的 z 阈值（z=(value_{t-1}-mean_train)/std_train）：0.0=均值、0.5=+0.5σ、1.0=+1σ；validation/recent/full 不重估 μ/σ。",
        "R578/R576 的 state_frame 已 shift(1) 使用 T-1 值；R640A 的逐日 regime 映射也只使用该序列，entry 仍为 open_t+1，严禁前视。",
        "R640A 的 top_rank/entry_score 放宽不会改变 max_positions=10 的持仓上限；它只是扩大候选集/降低门槛，不能假设组合会变得更分散或 beta 会机械上升。",
        "industry_cap=6 相对 3 是放宽行业集中限制，可能提高单一行业暴露而不是提高分散度；行业历史来自 r526 industry_history 的重建 proxy，不是严格发布时点 vintage。",
        "项目引擎没有原生 per-day execution-parameter 调度；R640A 用 runner 内 matrix-native strategy 适配器在单次连续 run 内按日生成 entry 信号，未修改 backend/app，未做分段拼接或跨段持仓处理。",
        "所有 63 个 run 走项目 engine 的 run_with_evidence + require_formal_evidence；formal_evidence 仅用于诊断证据，不是 project_formal 准入声明。",
        "Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。",
        "5x 成本是压力诊断，不是硬否决；3x full >= 6% 是硬 gate，无杠杆且最大平均敞口 <= 100%。",
        "R640A 不是 forward OOS、shadow 或 paper 证据；固定当前成分池历史结果不构成 active、订单或生产准入。",
        "R630/R637A/R578/R601 已发布文件字节保持不变；R640A 只新增证据，不修改旧 admission 或旧结论。",
    ]


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for point in POINTS:
        for window in ("full", "train", "validation", "recent"):
            for cost in COSTS_BY_WINDOW[window]:
                rows.append(
                    {
                        "kind": "grid",
                        "parameter": point["parameter"],
                        "threshold": point["threshold"],
                        "upside_top_rank": point["upside_top_rank"],
                        "window": window,
                        "cost": cost,
                    }
                )
    for window in ("full", "train", "validation", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            rows.append(
                {
                    "kind": "control",
                    "parameter": "static13_control",
                    "window": window,
                    "cost": cost,
                }
            )
    if len(rows) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"run matrix count {len(rows)} != {EXPECTED_RUN_COUNT}")
    return rows


def _r640d_gate_definitions() -> dict[str, Any]:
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
        raise RuntimeError("R640 gate definition key set changed")
    return dict(GATE_DEFINITIONS)


def _mirror_gate_definitions() -> dict[str, Any]:
    return dict(MIRROR_GATE_DEFINITIONS)


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R640 preregistration already exists: {PREREG}")
    loaded = _load_fixed(root)
    universe = loaded["universe"]
    prepared = loaded["prepared_matrix"]
    trend_state = loaded["trend_state"]
    snapshot = _snapshot_binding(root, universe, prepared, trend_state)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding(root)
    design = scientific_design()
    gates = _r640d_gate_definitions()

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
        "market_trend_score_source_tree": trend_state["source"]["tree_sha256"],
        "market_trend_score_series": trend_state["series_sha256"],
        "market_trend_score_definition": trend_state["definition_sha256"],
    }
    for threshold, item in trend_state["thresholds"].items():
        input_hashes[
            f"market_trend_score_strong_dates_{threshold.replace('.', '_')}"
        ] = item["strong_dates_sha256"]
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
            "portfolio_binding_required": True,
            "universe": universe,
            "trend_state": trend_state,
            "gate_definitions": gates,
            "mirror_gate_definitions": _mirror_gate_definitions(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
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
                "primary": "selected_trend_conditioned_point",
                "control": "static13_control",
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "beats_checks": "primary minus static13 control > 0",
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
            "coverage": {"start": "2022-01-05", "end": "2024-12-31", "sessions": 725},
            **{
                window: {
                    "start": str(WINDOWS[window][0]),
                    "end": str(WINDOWS[window][1]),
                    "load_start": prepared[window]["start"],
                    "load_end": prepared[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
            "pit_end": str(END),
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
            "fixed pool = current_members.json 300 ∩ train 2022-01-05..2024-12-31 coverage >=95% (725 sessions)",
            "market_trend_score raw scale is 0-100; T grid is explicitly mapped to train-window z of the T-1 shifted series",
            "market_trend_score source tree, full series hash, definition hash and strong-date hashes are frozen",
            "per-window kline tree + full tree + through-2026-11-05 tree are bound",
            "prepared matrix symbols/dates/rows/close_sha256 for full/train/validation/recent are measured before any return run",
            "runtime per-file code_sha256 and full code bundle are bound before any return run",
            "6 grid points × (full 2x/3x/5x + train/validation/recent 2x/3x) + R630 static13 control 9 runs = 63 runs",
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
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    prereg_hash = verify_sidecar(PREREG)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R640 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R640 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != _r640d_gate_definitions():
        raise RuntimeError("R640 prereg gate definitions changed")
    if prereg.parameters.get("mirror_gate_definitions") != _mirror_gate_definitions():
        raise RuntimeError("R640 prereg mirror gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R640 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R640 historical PIT claim must be false")
    if prereg.parameters.get("portfolio_binding_required") is not True:
        raise RuntimeError("R640 portfolio_binding_required must be true")

    loaded = _load_fixed(root) if with_prepared else None
    universe = loaded["universe"] if loaded else R630.build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R640 fixed universe changed: {key}")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R640 current_members.json changed")
    if universe["summary"]["selected_count"] != 283:
        raise RuntimeError("R640 fixed universe count changed")

    if loaded:
        trend_state = loaded["trend_state"]
        prepared = loaded["prepared_matrix"]
    else:
        # Without prepared matrices we can still re-hash the source series and universe;
        # prepared fingerprint checks require the full matrix load and happen in preflight.
        prepared = None
        trend_state = None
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
            raise RuntimeError(f"R640 input changed: {key}")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = tree_hash(
            KLINE,
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R640 window kline tree changed: {window}")
    if trend_state is not None:
        if trend_state != snapshot["market_trend_score"]:
            raise RuntimeError("R640 market_trend_score binding mismatch")
        frozen_trend = prereg.parameters["trend_state"]
        if trend_state["definition_sha256"] != frozen_trend["definition_sha256"]:
            raise RuntimeError("R640 market_trend_score definition changed")
        if trend_state["series_sha256"] != frozen_trend["series_sha256"]:
            raise RuntimeError("R640 market_trend_score series changed")
        for threshold, item in trend_state["thresholds"].items():
            if item["strong_dates_sha256"] != frozen_trend["thresholds"][threshold]["strong_dates_sha256"]:
                raise RuntimeError(f"R640 strong dates changed: T={threshold}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R640 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R640 runtime code file changed: {file_name}")
    source_binding = _source_binding(root)
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R640 published source artifact bytes changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "universe": universe,
        "snapshot_binding": snapshot,
        "runtime_code_binding": frozen_runtime,
        "source_artifact_binding": source_binding,
    }
    if loaded:
        if prepared != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R640 prepared matrix binding mismatch")
        result.update(
            {
                "prepared_matrix": prepared,
                "prepared_by_window": loaded["prepared_by_window"],
                "trend_state": trend_state,
                "candidate_panel": loaded["candidate_panel"],
                "runtime_fixed": loaded["runtime_fixed"],
                "p5": loaded["p5"],
                "service": loaded["service"],
                "coverage": loaded["coverage"],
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
        "gate_definitions": _r640d_gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_r640d_gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "trend_state_summary": {
            "definition_sha256": binding["trend_state"]["definition_sha256"],
            "series_sha256": binding["trend_state"]["series_sha256"],
            "train_mean": binding["trend_state"]["r640d_z_standardization"]["mean_train"],
            "train_std": binding["trend_state"]["r640d_z_standardization"]["std_train"],
            "thresholds": {
                key: {
                    "strong_dates_count": item["strong_dates_count"],
                    "day_counts": item["day_counts"],
                }
                for key, item in binding["trend_state"]["thresholds"].items()
            },
        },
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "expected_run_count": EXPECTED_RUN_COUNT,
        "run_matrix": _run_matrix_document(),
    }


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = _load_fixed(root)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "trend_state": loaded["trend_state"],
        "adapter_static_equivalence": _adapter_static_equivalence(loaded),
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(root),
        "expected_run_count": EXPECTED_RUN_COUNT,
        "run_matrix": _run_matrix_document(),
    }


def _check_manifest(run: dict[str, Any], frozen_runtime: dict[str, Any], label: str) -> dict[str, Any]:
    manifest_path = DATA / run["formal_evidence"]["manifest_path"]
    manifest_sha = sha256(manifest_path)
    if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
        raise RuntimeError(f"R640 manifest hash changed: {label}: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_runtime = manifest.get("runtime") or {}
    if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
        raise RuntimeError(f"R640 run code bundle mismatch: {label}: {manifest_path}")
    if manifest_runtime.get("code_files") != frozen_runtime["files"]:
        raise RuntimeError(f"R640 run code files mismatch: {label}: {manifest_path}")
    run["manifest_path"] = run["formal_evidence"]["manifest_path"]
    run["manifest_sha256"] = manifest_sha
    run["run_id"] = run["formal_evidence"]["run_id"]
    return run


def _run_control_window(
    loaded: dict[str, Any], window: str, cost: str
) -> dict[str, Any]:
    start, end = WINDOWS[window]
    label = f"r640d_static13_control_{window}_{cost}"
    print(f"R640: running control {window} {cost}", flush=True)
    run = R578._run_window(
        loaded["runtime_fixed"],
        loaded["service"],
        loaded["prepared_by_window"][window],
        score_field="core_score",
        sizing="equal",
        start=start,
        end=end,
        cost_label=cost,
        label=label,
    )
    return _check_manifest(run, loaded["runtime_code_binding"], label)


def _run_regime_window(
    loaded: dict[str, Any], point: dict[str, Any], window: str, cost: str
) -> dict[str, Any]:
    prepared = loaded["prepared_by_window"][window]
    service = loaded["service"]
    p5 = loaded["p5"]
    runtime_fixed = loaded["runtime_fixed"]
    trend = loaded["trend_state"]
    threshold_key = str(float(point["threshold"]))
    strong_dates = list(trend["thresholds"][threshold_key].get("strong_dates") or [])
    if not strong_dates:
        raise RuntimeError(f"R640 missing strong_dates for T={point['threshold']}")
    start, end = WINDOWS[window]
    label = f"r640d_{point['parameter']}_{window}_{cost}"
    print(f"R640: running {point['parameter']} {window} {cost}", flush=True)
    strategy_def = service.strategy_engine.get("factor_rank_research")
    config = R533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=int(FIXED_EXECUTION["max_positions"]),
        max_hold_days=int(FIXED_EXECUTION["max_hold_days"]),
        cost_label=cost,
        score_field="core_score",
    )
    config.params = {
        **(config.params or {}),
        "top_rank": int(point["upside"]["top_rank"]),
        "entry_score": int(point["upside"]["entry_score"]),
        "exit_score": int(FIXED_EXECUTION["exit_score"]),
        "max_industry_positions": 0,
        "industry_by_symbol": runtime_fixed["industries"],
        "regime_rules": {
            "threshold": float(point["threshold"]),
            "strong_dates": strong_dates,
            "upside": dict(point["upside"]),
            "defensive": dict(point["defensive"]),
            "basic_filter": dict(strategy_def.basic_filter),
        },
    }
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": float(FIXED_EXECUTION["stop_loss"]),
        "trailing_stop": FIXED_EXECUTION["trailing_stop"],
    }
    config.max_exposure_pct = float(FIXED_EXECUTION["max_exposure_pct"])
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R640:{label}: prepared signature mismatch")

    previous = strategy_def.matrix_strategy
    strategy_def.matrix_strategy = RegimeConditionalFactorRankMatrixStrategy()
    try:
        result = service.run_with_evidence(config, prepared=prepared)
    finally:
        strategy_def.matrix_strategy = previous
    if result.error:
        raise RuntimeError(f"R640:{label}: {result.error}")
    evidence = require_formal_evidence(result, label=f"R640:{label}", data_dir=DATA)
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    run = {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost,
        "point": point["parameter"],
        "threshold": float(point["threshold"]),
        "upside_top_rank": int(point["upside"]["top_rank"]),
        "stats": p5._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": {
            "schema_version": (evidence.get("formal_status") or {}).get("schema_version"),
            "run_id": (evidence.get("formal_status") or {}).get("run_id"),
            "persistence": (evidence.get("formal_status") or {}).get("persistence"),
            "lookahead": (evidence.get("formal_status") or {}).get("lookahead"),
            "execution_timing": (evidence.get("formal_status") or {}).get("execution_timing"),
            "manifest_path": (evidence.get("formal_status") or {}).get("manifest_path"),
            "manifest_sha256": (evidence.get("formal_status") or {}).get("manifest_sha256"),
        },
    }
    return _check_manifest(run, loaded["runtime_code_binding"], label)


def _metric_row(run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]) -> dict[str, Any]:
    metrics = R630._run_metrics(run, hs300, equal_weight)
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "point": run.get("point"),
        "threshold": run.get("threshold"),
        "upside_top_rank": run.get("upside_top_rank"),
        "stats": run["stats"],
        "trade_count": int(run["trade_count"]),
        "formal_evidence": run["formal_evidence"],
        "manifest_sha256": run["manifest_sha256"],
        "run_id": run["run_id"],
        "metrics": metrics,
    }


def _window_metric(relative: dict[str, Any], window: str) -> float:
    if window == "full":
        return float(relative["excess_hs300_annual"])
    if window == "recent":
        return float(relative["excess_hs300_recent"])
    if window == "validation":
        return float(relative["validation_excess_hs300_annual"])
    raise RuntimeError(f"unknown window: {window}")


def _select_primary_point(point_rows: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = [
        point
        for point in point_rows
        if point["train"]["metrics"].get("excess_sharpe") is not None
        and point["train"]["metrics"].get("excess_hs300_annual") is not None
    ]
    if not candidates:
        raise RuntimeError("R640 no point has finite train excess metrics")
    return max(
        candidates,
        key=lambda point: (
            float(point["train"]["metrics"]["excess_sharpe"]),
            float(point["train"]["metrics"]["excess_hs300_annual"]),
            -int(point["order"]),
        ),
    )


def _attach_bh_fdr(
    points: list[dict[str, Any]],
    raw_train: dict[str, dict[str, Any]],
    control_train: dict[str, Any],
) -> dict[str, Any]:
    p_values: list[float] = []
    for point in points:
        parameter = point["parameter"]
        stats = R601._nw_one_sided(
            R601._daily_delta(raw_train[parameter], control_train)
        )
        point["p_value"] = stats["p_value"]
        point["nw_t"] = stats["nw_t"]
        point["mean_daily_delta"] = stats["mean_daily_delta"]
        point["n_dates"] = stats["n_dates"]
        point["bh_p_role"] = "incremental_vs_r630_static13_control"
        if point["p_value"] is None:
            raise RuntimeError(f"R640 missing NW p-value for {parameter}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = round(float(q_value), 10) if q_value is not None else None
        if point["q_value"] is None:
            raise RuntimeError(f"R640 missing BH q-value for {point['parameter']}")
        point["bh_significant_q_le_0_20"] = float(point["q_value"]) <= BH_Q_MAX
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    return {
        "method": "newey_west_lag20_one_sided_positive_then_benjamini_hochberg",
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "newey_west_lag": NW_LAG,
        "bh_q_max_reported": BH_Q_MAX,
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "q_le_0_20": [point["parameter"] for point in points if point["bh_significant_q_le_0_20"]],
    }


def _regime_bucket_attribution(
    run: dict[str, Any], start: date, index_returns: dict[str, float], strong_dates: set[str]
) -> dict[str, Any]:
    series = R637A._daily_series(run["curve"], start, index_returns)
    rows: dict[str, Any] = {}
    for name, mask in (
        ("strong", np.asarray([day in strong_dates for day in series["days"]], dtype=bool)),
        ("defensive", np.asarray([day not in strong_dates for day in series["days"]], dtype=bool)),
    ):
        count = int(mask.sum())
        if count == 0:
            rows[name] = {"observations": 0}
            continue
        strategy_values = series["strategy"][mask]
        index_values = series["index"][mask]
        strategy_total = float(np.prod(1.0 + strategy_values) - 1.0)
        index_total = float(np.prod(1.0 + index_values) - 1.0)
        strategy_mean = float(strategy_values.mean())
        index_mean = float(index_values.mean())
        rows[name] = {
            "observations": count,
            "fraction": round(count / len(series["days"]), 10),
            "strategy_total_return": round(strategy_total, 10),
            "hs300_total_return": round(index_total, 10),
            "excess_total": round(strategy_total - index_total, 10),
            "strategy_mean_daily": round(strategy_mean, 12),
            "hs300_mean_daily": round(index_mean, 12),
            "mean_daily_excess": round(strategy_mean - index_mean, 12),
            "capture_ratio": round(strategy_mean / index_mean, 8) if index_mean != 0 else None,
        }
    rows["days_total"] = len(series["days"])
    return rows


def _beta_comparison(
    selected_runs: dict[str, dict[str, Any]],
    control_runs: dict[str, dict[str, Any]],
    index_returns: dict[str, float],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for window in ("full", "train", "validation", "recent"):
        start, _ = WINDOWS[window]
        selected = R637A._daily_series(selected_runs[window]["2x"]["curve"], start, index_returns)
        control = R637A._daily_series(control_runs[window]["2x"]["curve"], start, index_returns)
        selected_beta = R637A._hac_ols_beta(
            selected["strategy"] - selected["index"], selected["index"], lag=NW_LAG
        )
        control_beta = R637A._hac_ols_beta(
            control["strategy"] - control["index"], control["index"], lag=NW_LAG
        )
        out[window] = {
            "selected": selected_beta,
            "control": control_beta,
            "beta_excess_delta_selected_minus_control": (
                round(float(selected_beta["beta"]) - float(control_beta["beta"]), 10)
                if selected_beta.get("beta") is not None and control_beta.get("beta") is not None
                else None
            ),
            "observations": len(selected["days"]),
        }
    return out


def _monthly_comparison(
    selected_run: dict[str, Any], control_run: dict[str, Any], index_returns: dict[str, float]
) -> dict[str, Any]:
    selected_rows = R637A._monthly_analysis("selected", "validation", selected_run, index_returns)
    control_rows = R637A._monthly_analysis("static13_control", "validation", control_run, index_returns)
    control_by_month = {row["month"]: row for row in control_rows}
    rows: list[dict[str, Any]] = []
    for row in selected_rows:
        other = control_by_month.get(row["month"], {})
        rows.append(
            {
                "month": row["month"],
                "observations": row["observations"],
                "selected_strategy_return": row["strategy_return"],
                "selected_hs300_return": row["index_return"],
                "selected_excess": row["excess"],
                "control_strategy_return": other.get("strategy_return"),
                "control_hs300_return": other.get("index_return"),
                "control_excess": other.get("excess"),
                "excess_improvement": (
                    round(float(row["excess"]) - float(other["excess"]), 10)
                    if other.get("excess") is not None
                    else None
                ),
            }
        )
    target = {row["month"]: row for row in rows if row["month"] in {"2025-08", "2025-09"}}
    return {
        "rows": rows,
        "worst_month_selected": min(rows, key=lambda row: row["selected_excess"]) if rows else None,
        "2025_08": target.get("2025-08"),
        "2025_09": target.get("2025-09"),
        "worst_two_month_improvement": (
            round(
                float(target["2025-08"]["excess_improvement"] or 0.0)
                + float(target["2025-09"]["excess_improvement"] or 0.0),
                10,
            )
            if "2025-08" in target and "2025-09" in target
            else None
        ),
    }


def _control_reproduction(
    control_runs: dict[str, dict[str, Any]], hs300: dict[str, float], equal_weight: dict[str, float]
) -> dict[str, Any]:
    reference = json.loads(R630_RESULT.read_text(encoding="utf-8"))["metrics"]["variants"]["static_equal"]
    checks: list[dict[str, Any]] = []
    failures: list[str] = []
    for window in ("full", "train", "validation", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            actual = _metric_row(control_runs[window][cost], hs300, equal_weight)
            expected = reference[window][cost]
            fields: list[dict[str, Any]] = []
            for key in ("total_return", "annual_return", "sharpe", "max_drawdown", "avg_exposure", "n_trades", "sortino", "win_rate", "profit_factor", "worst"):
                same = actual["stats"].get(key) == expected["stats"].get(key)
                fields.append({"field": f"stats.{key}", "actual": actual["stats"].get(key), "expected": expected["stats"].get(key), "equal": same})
                if not same:
                    failures.append(f"{window}|{cost}:stats.{key}:{actual['stats'].get(key)!r}!={expected['stats'].get(key)!r}")
            same_trade = int(actual["trade_count"]) == int(expected["trade_count"])
            fields.append({"field": "trade_count", "actual": actual["trade_count"], "expected": expected["trade_count"], "equal": same_trade})
            if not same_trade:
                failures.append(f"{window}|{cost}:trade_count")
            for key in (
                "excess_hs300_annual",
                "excess_equal_weight_annual",
                "excess_sharpe",
                "downside_capture",
                "upside_capture",
                "returns_observations",
            ):
                same = actual["metrics"].get(key) == expected["metrics"].get(key)
                fields.append({"field": f"metrics.{key}", "actual": actual["metrics"].get(key), "expected": expected["metrics"].get(key), "equal": same})
                if not same:
                    failures.append(f"{window}|{cost}:metrics.{key}:{actual['metrics'].get(key)!r}!={expected['metrics'].get(key)!r}")
            checks.append({"window": window, "cost": cost, "pass": all(item["equal"] for item in fields), "fields": fields})
    if failures:
        raise RuntimeError("R640 control reproduction mismatch vs R630 static_equal: " + "; ".join(failures))
    return {
        "reference": {
            "research_id": "R630",
            "variant": "static_equal",
            "result_sha256": R630_RESULT_SHA256,
        },
        "checks": checks,
        "pass_count": sum(1 for row in checks if row["pass"]),
        "total": len(checks),
        "all_pass": True,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    loaded = {
        "universe": binding["universe"],
        "coverage": binding["coverage"],
        "prepared_by_window": binding["prepared_by_window"],
        "prepared_matrix": binding["prepared_matrix"],
        "runtime_fixed": binding["runtime_fixed"],
        "p5": binding["p5"],
        "service": binding["service"],
        "trend_state": binding["trend_state"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "candidate_panel": binding["candidate_panel"],
    }
    adapter_check = _adapter_static_equivalence(loaded)
    print(f"R640: adapter static equivalence: {adapter_check}", flush=True)

    hs300 = R554._load_hs300_returns(binding["service"])
    equal_weight = R554._load_equal_weight_returns(binding["candidate_panel"])
    index_returns = R637A._index_returns(binding["service"])

    control_runs: dict[str, dict[str, dict[str, Any]]] = {}
    for window in ("full", "train", "validation", "recent"):
        control_runs[window] = {}
        for cost in COSTS_BY_WINDOW[window]:
            run = _run_control_window(loaded, window, cost)
            run["metrics"] = R630._run_metrics(run, hs300, equal_weight)
            control_runs[window][cost] = run

    point_runs: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for point in POINTS:
        parameter = point["parameter"]
        point_runs[parameter] = {}
        for window in ("full", "train", "validation", "recent"):
            point_runs[parameter][window] = {}
            for cost in COSTS_BY_WINDOW[window]:
                run = _run_regime_window(loaded, point, window, cost)
                run["metrics"] = R630._run_metrics(run, hs300, equal_weight)
                point_runs[parameter][window][cost] = run

    point_run_count = sum(
        len(point_runs[point["parameter"]][window])
        for point in POINTS
        for window in ("full", "train", "validation", "recent")
    )
    if point_run_count != EXPECTED_POINT_RUN_COUNT:
        raise RuntimeError(f"R640A point run count {point_run_count} != {EXPECTED_POINT_RUN_COUNT}")
    if sum(len(c) for c in control_runs.values()) != EXPECTED_CONTROL_RUN_COUNT:
        raise RuntimeError("R640A control run count mismatch")
    total_runs = sum(
        len(point_runs[p["parameter"]][window])
        for p in POINTS
        for window in ("full", "train", "validation", "recent")
    ) + sum(len(control_runs[window]) for window in ("full", "train", "validation", "recent"))
    if total_runs != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R640 run count {total_runs} != {EXPECTED_RUN_COUNT}")

    control_relative = R578._relative_metrics(
        control_runs["full"]["2x"],
        control_runs["recent"]["2x"],
        control_runs["validation"]["2x"],
        hs300,
        equal_weight,
    )

    point_rows: list[dict[str, Any]] = []
    for point in POINTS:
        parameter = point["parameter"]
        runs_by_window = point_runs[parameter]
        relative = R578._relative_metrics(
            runs_by_window["full"]["2x"],
            runs_by_window["recent"]["2x"],
            runs_by_window["validation"]["2x"],
            hs300,
            equal_weight,
        )
        train = _metric_row(runs_by_window["train"]["2x"], hs300, equal_weight)
        train_3x = _metric_row(runs_by_window["train"]["3x"], hs300, equal_weight)
        validation = _metric_row(runs_by_window["validation"]["2x"], hs300, equal_weight)
        validation_3x = _metric_row(runs_by_window["validation"]["3x"], hs300, equal_weight)
        full = {
            cost: _metric_row(runs_by_window["full"][cost], hs300, equal_weight)
            for cost in COSTS_BY_WINDOW["full"]
        }
        recent = {
            cost: _metric_row(runs_by_window["recent"][cost], hs300, equal_weight)
            for cost in COSTS_BY_WINDOW["recent"]
        }
        point_rows.append(
            {
                "parameter": parameter,
                "order": point["order"],
                "params": {
                    "threshold": float(point["threshold"]),
                    "upside_top_rank": int(point["upside"]["top_rank"]),
                    "upside_entry_score": 60,
                    "upside_industry_cap": 6,
                    "defensive_top_rank": 20,
                    "defensive_entry_score": 70,
                    "defensive_industry_cap": 3,
                    "max_positions": 10,
                    "max_hold_days": 60,
                    "stop_loss": -0.12,
                    "exit_score": 40,
                },
                "train": train,
                "train_3x": train_3x,
                "validation": validation,
                "validation_3x": validation_3x,
                "full": full,
                "recent": recent,
                "relative_metrics": relative,
                "train_excess_sharpe": train["metrics"].get("excess_sharpe"),
                "train_annual_excess_hs300": train["metrics"].get("excess_hs300_annual"),
                "train_annual_return": train["stats"].get("annual_return"),
                "train_max_drawdown": train["stats"].get("max_drawdown"),
            }
        )

    raw_train = {point["parameter"]: point_runs[point["parameter"]]["train"]["2x"] for point in POINTS}
    bh_fdr = _attach_bh_fdr(point_rows, raw_train, control_runs["train"]["2x"])
    selected_point = _select_primary_point(point_rows)
    selected_id = selected_point["parameter"]
    selected_runs = point_runs[selected_id]
    selected_relative = selected_point["relative_metrics"]

    # Gate mapping uses R630's gate evaluator verbatim; internal variant names are
    # role placeholders, not R630's actual conditional/static variants.
    gate_runs: dict[str, dict[str, Any]] = {}
    for window in ("full", "train", "validation", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            gate_runs[f"conditional_equal|{window}|{cost}"] = selected_runs[window][cost]
            gate_runs[f"static_equal|{window}|{cost}"] = control_runs[window][cost]
    primary_gate = R630._evaluate_gate(
        gate_runs,
        "conditional_equal",
        "static_equal",
        selected_relative,
        control_relative,
        hs300,
        equal_weight,
    )
    mirror_gate = R630._evaluate_gate(
        gate_runs,
        "static_equal",
        "conditional_equal",
        control_relative,
        selected_relative,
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
        "static13_admitted_on_fixed_current_universe"
        if mirror_gate["pass"]
        else "static13_rejected_on_fixed_current_universe"
    )

    control_repro = _control_reproduction(control_runs, hs300, equal_weight)
    subperiod = R630._subperiod_comparison(
        selected_runs["full"]["2x"], control_runs["full"]["2x"], hs300
    )
    selected_threshold_key = str(float(selected_point["params"]["threshold"]))
    strong_dates = set(binding["trend_state"]["thresholds"][selected_threshold_key]["strong_dates"])
    regime_attribution = {
        "selected_parameter": selected_id,
        "threshold": selected_point["params"]["threshold"],
        "windows": {
            window: _regime_bucket_attribution(
                selected_runs[window]["2x"], WINDOWS[window][0], index_returns, strong_dates
            )
            for window in ("full", "train", "validation", "recent")
        },
    }
    beta_comparison = _beta_comparison(selected_runs, control_runs, index_returns)
    monthly_comparison = _monthly_comparison(
        selected_runs["validation"]["2x"], control_runs["validation"]["2x"], index_returns
    )

    # Standard parameter-MC diagnostic: truly call select_standard_parameter on the
    # same six points, but keep the frozen excess-Sharpe ranking as primary selector.
    mc_points = [
        {
            "parameter": row["parameter"],
            "params": row["params"],
            "train": point_runs[row["parameter"]]["train"]["2x"],
            "validation": point_runs[row["parameter"]]["validation"]["2x"],
            "recent": point_runs[row["parameter"]]["recent"]["2x"],
        }
        for row in point_rows
    ]
    mc_constraints = {
        "min_train_annual": 0.0,
        "max_mdd": -0.20,
        "min_trades": 30,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {
            "threshold": 0.0,
            "upside_top_rank": 40,
            "max_positions": 10,
            "max_hold_days": 60,
        },
    }
    mc_selection = select_standard_parameter(mc_points, mc_constraints)
    mc_selected = mc_selection.get("selected")
    if not isinstance(mc_selected, dict):
        raise RuntimeError("R640 select_standard_parameter did not select a point")
    mc_selected_row = next(
        row for row in point_rows if row["parameter"] == mc_selected.get("parameter")
    )
    mc_public_selected = {
        "parameter": mc_selected_row["parameter"],
        "params": mc_selected_row["params"],
        "train": mc_selected_row["train"],
        "validation": mc_selected_row["validation"],
        "recent": mc_selected_row["recent"]["2x"],
    }

    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": BOOTSTRAP_BLOCK,
        "bootstrap_paths": BOOTSTRAP_PATHS,
        "seed": 64001,
        "windows": {
            "train_2x": bootstrap_equity_curve(
                selected_runs["train"]["2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=64001,
            ),
            "validation_2x": bootstrap_equity_curve(
                selected_runs["validation"]["2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=64002,
            ),
            "full_2x": bootstrap_equity_curve(
                selected_runs["full"]["2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=64003,
            ),
            "recent_2x": bootstrap_equity_curve(
                selected_runs["recent"]["2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=64004,
            ),
        },
    }

    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r640d_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": row["parameter"],
                    "train": {
                        "annual_return": row["train"]["stats"].get("annual_return"),
                        "max_drawdown": row["train"]["stats"].get("max_drawdown"),
                    },
                    "validation": (
                        {"annual_return": row["validation"]["stats"].get("annual_return")}
                        if row is selected_point
                        else None
                    ),
                }
                for row in point_rows
            ],
            "bootstrap": bootstrap,
        }
        parameter_artifacts = build_standard_parameter_artifacts(
            plot_payload,
            Path(raw_dir),
            prefix="r640d_trend_conditioned_upside_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }

    parameter_mc = {
        "status": "complete",
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "grid_size": len(point_rows),
        "selected": mc_public_selected,
        "constraints": {
            "selection_metric": "train_2x_excess_sharpe_desc",
            "tie_breaker": "train_2x_annual_excess_hs300_desc",
            "validation_confirmed": True,
            "validation_gate_passed": bool(
                float(selected_relative["validation_excess_hs300_annual"]) >= -0.02
            ),
            "full_3x_excess_min": 0.06,
            "standard_selector_not_primary": True,
            "standard_selector_constraints": mc_constraints,
        },
        "bootstrap": bootstrap,
        "artifacts": parameter_artifacts,
    }
    standard_validation = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "R640 是纯历史固定当前成分池 diagnostic_simulation 参数网格，不产生 GBM 压力结论。",
        },
        parameter_mc,
        artifacts=parameter_artifacts,
    )
    checked = check_standard_validation_constraints(standard_validation, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R640 standard validation failed: {checked['errors']}")

    grid_rows: list[dict[str, Any]] = []
    for row in point_rows:
        for window in ("full", "train", "validation", "recent"):
            for cost in COSTS_BY_WINDOW[window]:
                if window == "full":
                    source = row["full"][cost]
                elif window == "recent":
                    source = row["recent"][cost]
                elif window == "train":
                    source = row["train"] if cost == "2x" else row["train_3x"]
                elif window == "validation":
                    source = row["validation"] if cost == "2x" else row["validation_3x"]
                else:
                    raise RuntimeError(f"unknown window in grid table: {window}")
                grid_rows.append(
                    {
                        "parameter": row["parameter"],
                        "threshold": row["params"]["threshold"],
                        "upside_top_rank": row["params"]["upside_top_rank"],
                        "window": window,
                        "cost": cost,
                        "annual_return": source["stats"].get("annual_return"),
                        "total_return": source["stats"].get("total_return"),
                        "sharpe": source["stats"].get("sharpe"),
                        "max_drawdown": source["stats"].get("max_drawdown"),
                        "avg_exposure": source["stats"].get("avg_exposure"),
                        "trade_count": source["trade_count"],
                        "excess_hs300_annual": source["metrics"].get("excess_hs300_annual"),
                        "excess_equal_weight_annual": source["metrics"].get("excess_equal_weight_annual"),
                        "excess_sharpe": source["metrics"].get("excess_sharpe"),
                        "downside_capture": source["metrics"].get("downside_capture"),
                        "upside_capture": source["metrics"].get("upside_capture"),
                        "returns_observations": source["metrics"].get("returns_observations"),
                    }
                )
    control_table = [
        {
            "window": window,
            "cost": cost,
            "annual_return": control_runs[window][cost]["stats"].get("annual_return"),
            "total_return": control_runs[window][cost]["stats"].get("total_return"),
            "sharpe": control_runs[window][cost]["stats"].get("sharpe"),
            "max_drawdown": control_runs[window][cost]["stats"].get("max_drawdown"),
            "avg_exposure": control_runs[window][cost]["stats"].get("avg_exposure"),
            "trade_count": control_runs[window][cost]["trade_count"],
            "excess_hs300_annual": control_runs[window][cost]["metrics"].get("excess_hs300_annual"),
            "excess_equal_weight_annual": control_runs[window][cost]["metrics"].get("excess_equal_weight_annual"),
            "excess_sharpe": control_runs[window][cost]["metrics"].get("excess_sharpe"),
            "downside_capture": control_runs[window][cost]["metrics"].get("downside_capture"),
            "upside_capture": control_runs[window][cost]["metrics"].get("upside_capture"),
            "returns_observations": control_runs[window][cost]["metrics"].get("returns_observations"),
        }
        for window in ("full", "train", "validation", "recent")
        for cost in COSTS_BY_WINDOW[window]
    ]

    run_manifest_rows: list[dict[str, Any]] = []
    for point in POINTS:
        parameter = point["parameter"]
        for window in ("full", "train", "validation", "recent"):
            for cost in COSTS_BY_WINDOW[window]:
                run = point_runs[parameter][window][cost]
                run_manifest_rows.append(
                    {
                        "kind": "grid",
                        "parameter": parameter,
                        "window": window,
                        "cost": cost,
                        "label": run["label"],
                        "run_id": run["run_id"],
                        "manifest_path": run["manifest_path"],
                        "manifest_sha256": run["manifest_sha256"],
                    }
                )
    for window in ("full", "train", "validation", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            run = control_runs[window][cost]
            run_manifest_rows.append(
                {
                    "kind": "control",
                    "parameter": "static13_control",
                    "window": window,
                    "cost": cost,
                    "label": run["label"],
                    "run_id": run["run_id"],
                    "manifest_path": run["manifest_path"],
                    "manifest_sha256": run["manifest_sha256"],
                }
            )
    run_manifest_rows.sort(key=lambda row: (row["kind"], row["parameter"], row["window"], row["cost"]))

    negative: list[str] = [
        f"primary {row['gate']}: {row['display']}; threshold {row['threshold']}; {row['gap']}"
        for row in primary_gate["failed_details"]
    ]
    negative.extend(
        f"mirror static13 {row['gate']}: {row['display']}; threshold {row['threshold']}; {row['gap']}"
        for row in mirror_gate["failed_details"]
    )
    if not negative:
        negative = ["none: selected point and static13 mirror both passed all 14 admission checks"]

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": binding["universe"],
        "coverage": binding["coverage"],
        "trend_state": binding["trend_state"],
        "grid_table": grid_rows,
        "control_table": control_table,
        "points": point_rows,
        "selection": {
            "selection_policy": "train_select_validation_confirm",
            "recent_used_for_selection": False,
            "selection_rule": {
                "selection_window": "train",
                "selection_cost": "2x",
                "metric": "excess_sharpe_desc",
                "tie_breaker": "annual_excess_hs300_desc",
                "final_tie_breaker": "grid_order_asc",
                "bh_fdr_filter_used": False,
            },
            "grid_size": len(point_rows),
            "selected": selected_point,
            "eligible": [
                {
                    "parameter": row["parameter"],
                    "params": row["params"],
                    "train_excess_sharpe": row["train"]["metrics"].get("excess_sharpe"),
                    "train_annual_excess_hs300": row["train"]["metrics"].get("excess_hs300_annual"),
                }
                for row in point_rows
                if row["train"]["metrics"].get("excess_sharpe") is not None
            ],
            "bh_fdr": bh_fdr,
            "bootstrap": bootstrap,
        },
        "relative_metrics": selected_relative,
        "control_relative_metrics": control_relative,
        "gate": primary_gate,
        "mirror_gate": mirror_gate,
        "failed_gates": primary_gate["failed_details"],
        "mirror_failed_gates": mirror_gate["failed_details"],
        "research_gate_conclusion": research_gate_conclusion,
        "mirror_research_gate_conclusion": mirror_research_gate_conclusion,
        "standard_parameter_mc": {
            "status": "complete",
            "selection_policy": mc_selection.get("selection_policy"),
            "recent_used_for_selection": mc_selection.get("recent_used_for_selection"),
            "grid_size": mc_selection.get("grid_size"),
            "constraints": mc_selection.get("constraints"),
            "selected": mc_selection.get("selected"),
            "eligible": mc_selection.get("eligible"),
            "rejected": mc_selection.get("rejected"),
            "note": "这是标准 parameter-MC 诊断调用；R640 primary 仍是冻结的 train 2x excess-Sharpe 排名。",
        },
        "standard_validation": standard_validation,
        "subperiod_comparison": subperiod,
        "regime_attribution": regime_attribution,
        "beta_comparison": beta_comparison,
        "monthly_validation": monthly_comparison,
        "control_reproduction": control_repro,
        "r630_static_reference": {
            "result_sha256": R630_RESULT_SHA256,
            "relative_metrics": {
                key: json.loads(R630_RESULT.read_text(encoding="utf-8"))["metrics"]["control_relative_metrics"][key]
                for key in (
                    "excess_hs300_annual",
                    "excess_hs300_recent",
                    "validation_excess_hs300_annual",
                    "excess_sharpe",
                    "downside_capture",
                    "upside_capture",
                )
            },
        },
        "run_count": total_runs,
        "run_matrix": _run_matrix_document(),
        "run_manifests": run_manifest_rows,
        "max_avg_exposure_all_runs": max(
            float(run["stats"].get("avg_exposure") or 0.0)
            for run in (
                [point_runs[p["parameter"]][w][c] for p in POINTS for w in ("full",) for c in COSTS_BY_WINDOW["full"]]
                + [control_runs["full"][c] for c in COSTS_BY_WINDOW["full"]]
            )
        ),
        "engine_support": {
            "native_per_day_execution_params": False,
            "native_mechanism": "StrategyBacktestConfig params/overrides static for whole run; regime_filter only gates entry dates",
            "implementation": "matrix-native RegimeConditionalFactorRankMatrixStrategy inside one continuous run_with_evidence",
            "equity_curve_stitching": False,
            "cross_segment_position_handling": "not applicable (single continuous run)",
            "adapter_static_equivalence": adapter_check,
        },
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
    }
    gate_results: dict[str, Any] = {
        "primary_variant": "selected_trend_conditioned_point",
        "control_variant": "static13_control",
        "selected_point": selected_id,
        "selected_params": selected_point["params"],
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
            "primary_variant": "static13_control",
            "control_variant": "selected_trend_conditioned_point",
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
        "gate_definitions": _r640d_gate_definitions(),
        "mirror_gate_definitions": _mirror_gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_r640d_gate_definitions()),
    }
    payload_for_md = {
        "research_id": RESEARCH_ID,
        "preregistration_sha256": binding["preregistration_sha256"],
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "mirror_research_gate_conclusion": mirror_research_gate_conclusion,
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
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
                sha256(R601_RESULT),
                sha256(R630_RESULT),
                sha256(R637A_RESULT),
                verify_sidecar(R640_ATTEMPT1),
                verify_sidecar(R640A_ATTEMPT1),
                verify_sidecar(R640B_ATTEMPT1),
                verify_sidecar(R640C_RESULT),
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
    published = None
    last_error: Exception | None = None
    for attempt in range(1, 11):
        try:
            published = publish_research_artifacts(
                DATA,
                preregistration_path=PREREG,
                result=result,
                markdown=_render_markdown(payload_for_md),
                operation="r640d_trend_conditioned_upside_published",
                attachments=[(name, content) for name, content in attachment_bytes.items()],
            )
            break
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            pause = random.uniform(5.0, 30.0)
            print(f"R640 publication lock busy (attempt {attempt}/10); retrying in {pause:.1f}s", file=sys.stderr)
            time.sleep(pause)
    if published is None:
        raise RuntimeError(f"R640 publication failed: {last_error}")
    return {
        **result.model_dump(mode="json"),
        "published": published.__dict__,
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": {"points": point_runs, "control": control_runs},
    }


def _fmt_percent(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.2%}"


def _fmt_num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.{digits}f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gate = payload["gate_results"]
    selected = metrics["selection"]["selected"]
    selected_id = selected["parameter"]
    trend = metrics["trend_state"]
    lines = [
        "# R640D — 指数趋势条件化的上行参与（beta 预算管理，attempts 继续）",
        "",
        "> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。",
        f"> 结论：`{payload['conclusion']}`；research_gate_conclusion=`{payload['research_gate_conclusion']}`；mirror=`{payload['mirror_research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 选中点：`{selected_id}`（T={_fmt_num(selected['params']['threshold'], 1)}，upside top_rank={selected['params']['upside_top_rank']}）。",
        f"- train 2x 年化超额 HS300：{_fmt_percent(selected['train']['metrics']['excess_hs300_annual'])}；train 2x excess Sharpe：{_fmt_num(selected['train']['metrics']['excess_sharpe'])}。",
        f"- validation 2x 年化超额：{_fmt_percent(metrics['relative_metrics']['validation_excess_hs300_annual'])}；recent：{_fmt_percent(metrics['relative_metrics']['excess_hs300_recent'])}；full：{_fmt_percent(metrics['relative_metrics']['excess_hs300_annual'])}。",
        f"- static13 control（R630 static 原样重跑）full：{_fmt_percent(metrics['control_relative_metrics']['excess_hs300_annual'])}；validation：{_fmt_percent(metrics['control_relative_metrics']['validation_excess_hs300_annual'])}；recent：{_fmt_percent(metrics['control_relative_metrics']['excess_hs300_recent'])}。",
        f"- 14 条 gate：primary {sum(1 for v in gate['checks'].values() if v)} 通过 / {sum(1 for v in gate['checks'].values() if not v)} 失败；失败：{', '.join('`'+x+'`' for x in gate['failed']) if gate['failed'] else '无'}。",
        f"- mirror（static13 作 primary）：{sum(1 for v in gate['mirror']['checks'].values() if v)} 通过 / {sum(1 for v in gate['mirror']['checks'].values() if not v)} 失败；失败：{', '.join('`'+x+'`' for x in gate['mirror']['failed']) if gate['mirror']['failed'] else '无'}。",
        f"- 更换机制：validation 年化超额 {_fmt_percent(metrics['relative_metrics']['validation_excess_hs300_annual'])} vs control {_fmt_percent(metrics['control_relative_metrics']['validation_excess_hs300_annual'])}，改善 {_fmt_percent(float(metrics['relative_metrics']['validation_excess_hs300_annual']) - float(metrics['control_relative_metrics']['validation_excess_hs300_annual']))}。",
        "",
        "## 引擎支持性与实现",
        "",
        "- `StrategyBacktestConfig` 的 `params/overrides` 是整段静态的；`regime_filter` 只按日过滤入场日期，不支持逐日切换 top_rank / entry_score / industry_cap。",
        "- R640D 在 runner 内实现 `RegimeConditionalFactorRankMatrixStrategy`：复用项目 matrix-native strategy 接口，在一次连续 `run_with_evidence` 内按日生成 entry/exit 掩码。",
        "- 因此没有分段拼接，也没有跨段持仓处理；回测是单一连续组合。该逻辑只存在于 runner 中，未修改 `backend/app/`。",
        f"- 适配器静态等价自检（最终 pipeline 信号，回测真正消费的层级）：operational={metrics['engine_support']['adapter_static_equivalence']['operational_equivalence']}、pipeline_entry={metrics['engine_support']['adapter_static_equivalence']['pipeline_entry_equal']}、pipeline_exit={metrics['engine_support']['adapter_static_equivalence']['pipeline_exit_equal']}、score={metrics['engine_support']['adapter_static_equivalence']['score_equal']}；raw strategy entry={metrics['engine_support']['adapter_static_equivalence']['raw_strategy_entry_equal']}（预期为 false，因为适配器内部预执行了 basic filter 与第二次 industry cap）。",
        "",
        "## market_trend_score 量纲与 T 的定义",
        "",
        f"- 原始 `market_trend_score` 量纲：{trend['raw_scale']['min']:.0f}..{trend['raw_scale']['max']:.0f}，均值 {trend['raw_scale']['mean']:.4f}、标准差 {trend['raw_scale']['std']:.4f}；它不是 z。上游是 `regime_builder` 的 0-100 trend 维度分。",
        f"- R578/R576 `state_frame`：macro 值先 `shift(1)` 成 T-1 可用值，再用训练窗中位数做 high/low；R640 复用同一个 T-1 序列。",
        f"- R640 z：`z_t = (state_value_t - mean_train) / std_train`；mean_train={trend['r640d_z_standardization']['mean_train']:.10f}，std_train={trend['r640d_z_standardization']['std_train']:.10f}。validation/recent/full 不重估。",
        "- T=0.0 表示训练窗均值以上；T=0.5 / 1.0 表示 +0.5σ / +1σ。缺失 z 归入 defensive。",
        "",
        "### validation 日数占比（各 T）",
        "",
        "| T | validation 总日 | 趋势强日 | 非趋势日 | 趋势强占比 |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for threshold, item in trend["thresholds"].items():
        counts = item["day_counts"]["validation"]
        lines.append(
            f"| {_fmt_num(threshold, 1)} | {counts['total']} | {counts['strong']} | {counts['defensive']} | {_fmt_percent(counts['strong_fraction'])} |"
        )
    lines += [
        "",
        "## 6 点网格（2x）",
        "",
        "| 参数 | T | upside rank | train 年化超额 | train excess Sharpe | validation 年化超额 | recent 年化超额 | full 年化超额 | BH q |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["points"]:
        lines.append(
            "| `{}` | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                row["parameter"],
                _fmt_num(row["params"]["threshold"], 1),
                row["params"]["upside_top_rank"],
                _fmt_percent(row["train"]["metrics"]["excess_hs300_annual"]),
                _fmt_num(row["train"]["metrics"]["excess_sharpe"]),
                _fmt_percent(row["validation"]["metrics"]["excess_hs300_annual"]),
                _fmt_percent(row["recent"]["2x"]["metrics"]["excess_hs300_annual"]),
                _fmt_percent(row["full"]["2x"]["metrics"]["excess_hs300_annual"]),
                _fmt_num(row.get("q_value"), 4),
            )
        )
    lines += [
        "",
        "## 6 点 × 窗口 × 成本数字表",
        "",
        "| 参数 | 窗口 | 成本 | 年化收益 | 总收益 | Sharpe | MDD | 平均敞口 | 交易数 | 年化超额 HS300 | excess Sharpe | 下行 capture | 上行 capture |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["grid_table"]:
        lines.append(
            "| `{}` | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                row["parameter"],
                row["window"],
                row["cost"],
                _fmt_percent(row["annual_return"]),
                _fmt_percent(row["total_return"]),
                _fmt_num(row["sharpe"]),
                _fmt_percent(row["max_drawdown"]),
                _fmt_percent(row["avg_exposure"]),
                row["trade_count"],
                _fmt_percent(row["excess_hs300_annual"]),
                _fmt_num(row["excess_sharpe"]),
                _fmt_num(row["downside_capture"]),
                _fmt_num(row["upside_capture"]),
            )
        )
    lines += [
        "",
        "## static13 control（R630 static 原样 9 run 重跑）",
        "",
        "| 窗口 | 成本 | 年化收益 | Sharpe | MDD | 交易数 | 年化超额 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["control_table"]:
        lines.append(
            f"| {row['window']} | {row['cost']} | {_fmt_percent(row['annual_return'])} | {_fmt_num(row['sharpe'])} | {_fmt_percent(row['max_drawdown'])} | {row['trade_count']} | {_fmt_percent(row['excess_hs300_annual'])} |"
        )
    lines += [
        "",
        f"- control 逐位校验：{metrics['control_reproduction']['pass_count']}/{metrics['control_reproduction']['total']} run 的 stats/trade_count/metrics 字段与 R630 result `{R630_RESULT_SHA256}` 完全一致。",
        "",
        "## 选中点 14 条 gate",
        "",
        "| check | 结果 | 阈值/对照 | 说明 |",
        "| --- | --- | --- | --- |",
    ]
    for row in gate["gate_table"]:
        lines.append(
            f"| `{row['check']}` | {'PASS' if row['pass'] else 'FAIL'} | {row.get('threshold')} | {row.get('display')}；{row.get('gap')} |"
        )
    lines += [
        "",
        "## 趋势 / 非趋势分档超额（选中点，2x）",
        "",
        "口径：按持有日 HS300 收益分组；strategy / HS300 为该组交易日内复合收益，excess=复合收益差；capture=日均策略收益/日均指数收益。",
        "",
        "| 窗口 | 档 | 日数 | 占比 | 策略复合 | HS300 复合 | 复合超额 | 日均超额 | capture |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window in ("full", "train", "validation", "recent"):
        for bucket in ("strong", "defensive"):
            row = metrics["regime_attribution"]["windows"][window][bucket]
            if row.get("observations", 0) == 0:
                continue
            lines.append(
                f"| {window} | {bucket} | {row['observations']} | {_fmt_percent(row['fraction'])} | {_fmt_percent(row['strategy_total_return'])} | {_fmt_percent(row['hs300_total_return'])} | {_fmt_percent(row['excess_total'])} | {_fmt_percent(row['mean_daily_excess'])} | {_fmt_num(row['capture_ratio'])} |"
            )
    lines += [
        "",
        "## beta_excess（NW20 HAC）变化",
        "",
        "模型：`excess_t = alpha + beta_excess * r_index,t + eps_t`，Bartlett Newey-West lag=20；beta_strategy=beta_excess+1。",
        "",
        "| 窗口 | selected beta_excess | control beta_excess | Δ(selected-control) | selected beta t |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for window in ("full", "train", "validation", "recent"):
        item = metrics["beta_comparison"][window]
        lines.append(
            f"| {window} | {_fmt_num(item['selected'].get('beta'), 4)} | {_fmt_num(item['control'].get('beta'), 4)} | {_fmt_num(item.get('beta_excess_delta_selected_minus_control'), 4)} | {_fmt_num(item['selected'].get('beta_newey_west_t'), 2)} |"
        )
    lines += [
        "",
        "## 2025-08 / 2025-09 最差月改善",
        "",
        "| 月 | selected 策略 | HS300 | selected 超额 | control 超额 | 改善 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key in ("2025_08", "2025_09"):
        row = metrics["monthly_validation"].get(key)
        if row:
            lines.append(
                f"| {row['month']} | {_fmt_percent(row['selected_strategy_return'])} | {_fmt_percent(row['selected_hs300_return'])} | {_fmt_percent(row['selected_excess'])} | {_fmt_percent(row['control_excess'])} | {_fmt_percent(row['excess_improvement'])} |"
            )
    lines += [
        "",
        f"- 两月改善合计：{_fmt_percent(metrics['monthly_validation'].get('worst_two_month_improvement'))}。",
        "",
        "## 与 R630 static 对照",
        "",
        "| 指标 | R640 选中点 | R630 static13 | 变化 |",
        "| --- | ---: | ---: | ---: |",
        f"| full 年化超额 | {_fmt_percent(metrics['relative_metrics']['excess_hs300_annual'])} | {_fmt_percent(metrics['r630_static_reference']['relative_metrics']['excess_hs300_annual'])} | {_fmt_percent(float(metrics['relative_metrics']['excess_hs300_annual']) - float(metrics['r630_static_reference']['relative_metrics']['excess_hs300_annual']))} |",
        f"| validation 年化超额 | {_fmt_percent(metrics['relative_metrics']['validation_excess_hs300_annual'])} | {_fmt_percent(metrics['r630_static_reference']['relative_metrics']['validation_excess_hs300_annual'])} | {_fmt_percent(float(metrics['relative_metrics']['validation_excess_hs300_annual']) - float(metrics['r630_static_reference']['relative_metrics']['validation_excess_hs300_annual']))} |",
        f"| recent 年化超额 | {_fmt_percent(metrics['relative_metrics']['excess_hs300_recent'])} | {_fmt_percent(metrics['r630_static_reference']['relative_metrics']['excess_hs300_recent'])} | {_fmt_percent(float(metrics['relative_metrics']['excess_hs300_recent']) - float(metrics['r630_static_reference']['relative_metrics']['excess_hs300_recent']))} |",
        "",
        "## 运行、绑定与哈希",
        "",
        f"- run 数：{metrics['run_count']}（6 点 × 9 + static13 control × 9）。",
        f"- runner sha256：`{sha256(Path(__file__).resolve())}`。",
        f"- preregistration sha256：`{payload.get('preregistration_sha256')}`。",
        f"- result / markdown sha256 见 sidecar；台账 record_id 见运行输出。",
        f"- kline full tree：`{metrics['snapshot_binding']['kline_daily_enriched_full']['sha256']}`。",
        f"- v3 timeseries tree：`{metrics['snapshot_binding']['v3_timeseries']['sha256']}`。",
        f"- market_trend_score definition sha256：`{trend['definition_sha256']}`。",
        f"- prepared matrix full close：`{metrics['prepared_matrix_binding']['full']['close_sha256']}`。",
        f"- runtime code bundle：`{metrics['runtime_code_binding']['code_sha256']}`。",
        "",
        "## 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += [
        "",
        "## 未尽事项",
        "",
        "- R640 只测试 6 个冻结点；没有事后扩展 T/rank 网格。",
        "- top_rank/entry_score 放宽不等于增加 max_positions；若 beta 没改善，需要下一轮直接研究仓位/杠杆 beta 预算，而不是继续调选股门槛。",
        "- 固定当前成分池的 survivorship bias 无法在本地补回；不可将结果解释为历史 PIT alpha。",
        "- 本结果不是 forward OOS/shadow/paper 证据，不可升级 active。",
        "",
    ]
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    path = RESEARCH / "r640d_attempt1_failure.json"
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
        raise FileExistsError("R640 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R640 failed; attempt record written to {attempt}", file=sys.stderr)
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
                "selected_point": payload["gate_results"]["selected_point"],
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
