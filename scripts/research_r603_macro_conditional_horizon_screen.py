#!/usr/bin/env python3
"""R603: R576 因子 × 宏观条件 IC 的持有期维度筛查（horizon 10/20）。

研究问题：R576 在 horizon=5 上检验过的 13 个 ext_alt_hs300 因子 × 27 个宏观
条件，在 horizon=10 与 horizon=20 上是否仍存在条件 IC 差异。

数据流与 R587C 修正版一致：
    macro_daily（一行/交易日） -> R576.state_frame -> R577.block_permutation_test
    symbol×date 面板 -> date-level rank IC -> 条件 IC 比较

本 runner 是纯统计筛查，不产生组合收益、交易建议或生产输出。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.research_windows import (  # noqa: E402
    ResearchWindow,
    add_forward_return_label,
    assign_research_window,
    window_diagnostics,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

# 合同声明：必须是字面量顶层赋值，供 scripts/audit_research_contract.py 提取。
RESEARCH_ID = "R603"
RESEARCH_TYPE = "statistical_screen"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r603_macro_conditional_horizon_screen_preregistration.json"
)
RUNNER = "scripts/research_r603_macro_conditional_horizon_screen.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r603_macro_conditional_horizon_screen_result.json"
MARKDOWN = RESEARCH / "r603_macro_conditional_horizon_screen_result.md"

V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
V4_EXPECTED_ROWS_PER_DATE = 459

R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R576_PREREG = RESEARCH / "r576_macro_conditional_ic_preregistration.json"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R577_PREREG = RESEARCH / "r577_macro_conditional_confirmation_preregistration.json"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R587C_RUNNER = ROOT / "scripts" / "research_r587c_market_conditioner_ic_prescreen.py"
R587C_PREREG = RESEARCH / "r587c_market_conditioner_ic_prescreen_preregistration.json"
R587C_RESULT = RESEARCH / "r587c_market_conditioner_ic_prescreen_result.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)

HORIZONS = (10, 20)
PRIMARY_BLOCK_SIZE = 5
SENSITIVITY_BLOCK_SIZES = (20, 60)
PERMUTATIONS = 1000
SEED = 603001
MAX_FDR_Q = 0.20
MIN_ABS_IC_DIFF = 0.005
MIN_DATES_PER_STATE = 100
MINIMUM_VALID_DATES = 500
MINIMUM_CROSS_SECTION = 30

# R599 识别的七个 2026-10-19 后停更宏观字段（最后有值 2026-10-16）。
# selection 截止 2025-10-13，不受影响；recent 披露需要标注尾部缺失。
STALE7_RECENT = (
    "ah_premium_chg_1m",
    "ah_premium_z",
    "hs300_turnover_z",
    "margin_safety_z",
    "nh_nl_diff_20d",
    "nh_nl_diff_z",
    "shibor_tightness_z",
)


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not path.is_file() or not side.is_file():
        raise FileNotFoundError(path)
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(root.glob("date=*/part.parquet"))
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


R576 = _load_module("research_r576_macro_conditional_ic")
R577 = _load_module("research_r577_macro_conditional_confirmation")
R587C = _load_module("research_r587c_market_conditioner_ic_prescreen")
R581 = _load_module("research_r581_untested_factor_screen")


def _load_r576_parameters() -> dict[str, Any]:
    """从 R576 冻结预注册读取 27 个宏观与 13 个候选因子。"""
    verify_sidecar(R576_PREREG)
    payload = json.loads(R576_PREREG.read_text(encoding="utf-8"))
    params = payload.get("parameters") or {}
    macros = params.get("macros")
    candidates = params.get("candidates")
    if not isinstance(macros, list) or not isinstance(candidates, list):
        raise RuntimeError("R576 preregistration parameters.macros/candidates missing")
    if len(macros) != 27 or len(candidates) != 13:
        raise RuntimeError(
            f"R576 universe changed: macros={len(macros)}, candidates={len(candidates)}"
        )
    return params


R576_PARAMS = _load_r576_parameters()
MACROS = tuple(str(item) for item in R576_PARAMS["macros"])
FACTOR_IDS = tuple(str(item) for item in R576_PARAMS["candidates"])


def _window(horizon: int) -> ResearchWindow:
    return ResearchWindow(
        train_start=START,
        train_end=TRAIN_END,
        validation_start=VALIDATION_START,
        validation_end=VALIDATION_END,
        recent_start=RECENT_START,
        end=END,
        label_horizon=horizon,
        embargo_sessions=0,
    )


def _pair_universe() -> list[dict[str, Any]]:
    """固定顺序的 13 × 27 × 2 = 702 pair 全集。"""
    return [
        {"horizon": horizon, "macro_id": macro_id, "factor_id": factor_id}
        for horizon in HORIZONS
        for macro_id in MACROS
        for factor_id in FACTOR_IDS
    ]


def _pair_universe_hash() -> str:
    lines = [
        f"{RESEARCH_ID}|{macro_id}|{factor_id}|{horizon}"
        for horizon in HORIZONS
        for macro_id in MACROS
        for factor_id in FACTOR_IDS
    ]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _input_paths() -> dict[str, Path]:
    return {
        "r576_runner": R576_RUNNER,
        "r576_preregistration": R576_PREREG,
        "r576_result": R576_RESULT,
        "r577_runner": R577_RUNNER,
        "r577_preregistration": R577_PREREG,
        "r577_result": R577_RESULT,
        "r577a_runner": R577A_RUNNER,
        "r577a_result": R577A_RESULT,
        "r587c_runner": R587C_RUNNER,
        "r587c_preregistration": R587C_PREREG,
        "r587c_result": R587C_RESULT,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_paths().items()}
    hashes["v4_dataset"] = _tree_hash(V4_TIMESERIES)
    return hashes


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "R576 的 13 个因子 × 27 个宏观条件在 horizon=10 与 horizon=20 上"
            "是否仍存在方向未知的条件 IC 差异？"
        ),
        "hypothesis": (
            "部分 R576 因子-宏观组合的 conditional IC 差异在 10 日或 20 日"
            "持有期上仍达到 |IC diff| >= 0.005，并通过 pair 与 macro-horizon "
            "两级 BH-FDR <= 0.20。"
        ),
        "research_type": RESEARCH_TYPE,
        "factor_ids": list(FACTOR_IDS),
        "macros": list(MACROS),
        "horizons": list(HORIZONS),
        "pair_count": len(FACTOR_IDS) * len(MACROS) * len(HORIZONS),
        "pair_universe": _pair_universe(),
        "pair_universe_sha256": _pair_universe_hash(),
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
            "value_column_count": 111,
            "macro_aggregation": (
                "v4 timeseries 按 date group_by，first non-null 聚合成一行/日，"
                "并校验每个宏观每日至多一个非空值"
            ),
            "price_panel": (
                "R581.build_price_panel + r526 PIT membership + v4 factor join；"
                "每个 horizon 独立 add_forward_return_label/assign_research_window"
            ),
        },
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
            "horizons": list(HORIZONS),
            "label_end_purge": True,
        },
        "protocol": {
            "state_rule": (
                "macro_daily（严格一行/日）先按交易日 shift(1) 形成 T-1 可得值，"
                "再用训练窗口 2022-05-05..2024-12-31 的中位数拆成 low/high"
            ),
            "primary_test": "R577.block_permutation_test 连续区块置换",
            "block_sizes": {
                "primary": PRIMARY_BLOCK_SIZE,
                "sensitivity": list(SENSITIVITY_BLOCK_SIZES),
            },
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "pair_seed": (
                "SEED + int(sha256(f'R603|{macro}|{factor}|{horizon}|{block_size}')[:8], 16)"
            ),
            "pair_count": len(FACTOR_IDS) * len(MACROS) * len(HORIZONS),
            "multiple_testing": {
                "pair_bh": "BH over 固定 702 个 pair 的 block_perm_p（缺失 p 记 1.0）",
                "cell_p": "min(1, 13 * min(pair_p within (macro, horizon)))",
                "cell_bh": "BH over 固定 54 个 (macro, horizon) cell p",
            },
            "gate": {
                "min_abs_ic_diff": MIN_ABS_IC_DIFF,
                "pair_fdr_q_max": MAX_FDR_Q,
                "cell_fdr_q_max": MAX_FDR_Q,
                "valid_dates_ge_30_min": MINIMUM_VALID_DATES,
                "median_cross_section_min": MINIMUM_CROSS_SECTION,
                "n_low_min": MIN_DATES_PER_STATE,
                "n_high_min": MIN_DATES_PER_STATE,
                "direction": "direction-agnostic: |ic_diff| >= 0.005，报告 ic_diff 符号",
                "missing_macro_policy": "data_gap；pair p=1.0；702 BH 分母不剔除",
            },
            "recent_policy": "disclosure only; never used for selection",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "条件 IC 持有期筛查不产生组合路径",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "horizon 10/20 是预注册固定网格，不是参数搜索",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    # 冻结前确认来源预注册 sidecar 完整，避免把篡改后的清单带入 R603。
    for path in (R576_PREREG, R577_PREREG, R587C_PREREG):
        verify_sidecar(path)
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
        "data_source": f"project_data_{V4_ID}_with_r581_price_panel_and_r526_pit_membership",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["protocol"]["gate"],
        "falsification_checks": [
            "state_frame 只接收 date-level macro_daily；symbol×date 面板绝不传入",
            "macro_daily 每个日期恰好一行，且每个宏观每日至多一个非空值",
            "13 factors × 27 macros × 2 horizons = 702 固定 pair 全集",
            "horizon 10/20 分别独立 add_forward_return_label 与 assign_research_window",
            "固定 702 pair BH 家族；缺失或 state 样本不足 pair 的 p=1.0 且不剔除",
            "54 个 (macro,horizon) cell 的 p=min(1, 13*min(pair_p))，BH over 54",
            "primary block size=5, 1000 permutations；20/60 仅敏感性披露",
            "direction-agnostic |ic_diff|>=0.005，但 finalist 必须报告符号",
            "recent 仅披露，不参与 selection",
            "no portfolio return, GBM, active version, order, paper target, or production output",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> str:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R603 runner hash changed")
    for name, expected in _input_hashes().items():
        if prereg["input_hashes"].get(name) != expected:
            raise RuntimeError(f"R603 input changed: {name}")
    params = prereg["parameters"]
    if set(params["factor_ids"]) != set(FACTOR_IDS):
        raise RuntimeError("R603 factor set changed")
    if set(params["macros"]) != set(MACROS):
        raise RuntimeError("R603 macro set changed")
    if tuple(params["horizons"]) != HORIZONS:
        raise RuntimeError("R603 horizon set changed")
    if int(params["pair_count"]) != len(FACTOR_IDS) * len(MACROS) * len(HORIZONS):
        raise RuntimeError("R603 pair count changed")
    if params["pair_universe_sha256"] != _pair_universe_hash():
        raise RuntimeError("R603 pair universe changed")
    return prereg_hash


def _timeseries_columns() -> set[str]:
    parts = sorted(V4_TIMESERIES.glob("date=*/part.parquet"))
    if not parts:
        raise FileNotFoundError(V4_TIMESERIES)
    return set(pl.read_parquet_schema(parts[0]).keys())


def _load_v4_macro_daily(root: Path = ROOT) -> tuple[pl.DataFrame, dict[str, Any]]:
    """把 v4 宏观字段聚合成严格一行/日的 macro_daily。"""
    from app.factor_research.extended_parameter_data import _scan_timeseries_fields

    available = _timeseries_columns()
    missing = [macro_id for macro_id in MACROS if macro_id not in available]
    present = [macro_id for macro_id in MACROS if macro_id in available]
    frame = _scan_timeseries_fields(V4_TIMESERIES, present)
    aggs: list[pl.Expr] = []
    for macro_id in present:
        aggs.append(pl.col(macro_id).drop_nulls().first().alias(macro_id))
        aggs.append(pl.col(macro_id).drop_nulls().n_unique().alias(f"_{macro_id}_nunique"))
    daily = frame.group_by("date").agg(aggs).sort("date")
    inconsistent = {
        macro_id: int(daily[f"_{macro_id}_nunique"].max() or 0)
        for macro_id in present
        if int(daily[f"_{macro_id}_nunique"].max() or 0) > 1
    }
    if inconsistent:
        raise RuntimeError(f"v4 macro 在同一日期存在多个值: {inconsistent}")
    for macro_id in missing:
        daily = daily.with_columns(pl.lit(None, dtype=pl.Float64).alias(macro_id))
    daily = daily.select(["date", *MACROS]).sort("date")
    if daily.height != daily["date"].n_unique():
        raise RuntimeError("macro_daily 不是一行/日")
    v4_rows = int(frame.height)
    v4_dates = int(frame["date"].n_unique())
    evidence = {
        "v4_rows": v4_rows,
        "v4_dates": v4_dates,
        "expected_rows_per_date": V4_EXPECTED_ROWS_PER_DATE,
        "row_count_ok": v4_rows == v4_dates * V4_EXPECTED_ROWS_PER_DATE,
        "missing_macros": missing,
        "inconsistent_dates": inconsistent,
        "macro_daily_rows": int(daily.height),
        "macro_daily_unique_dates": int(daily["date"].n_unique()),
    }
    if not evidence["row_count_ok"]:
        raise RuntimeError(
            f"v4 macro rows/date invariant failed: rows={v4_rows}, dates={v4_dates}"
        )
    return daily, evidence


def _load_v4_factor_frame(root: Path = ROOT) -> tuple[pl.DataFrame, dict[str, Any]]:
    """读取 R576 的 13 个候选因子，缺失字段以 null 保留并记录。"""
    from app.factor_research.extended_parameter_data import _scan_timeseries_fields

    available = _timeseries_columns()
    mapping = {factor_id: factor_id.removeprefix("ext_alt_hs300_") for factor_id in FACTOR_IDS}
    missing = [factor_id for factor_id, field in mapping.items() if field not in available]
    present = {factor_id: field for factor_id, field in mapping.items() if field in available}
    frame = _scan_timeseries_fields(V4_TIMESERIES, sorted(set(present.values())))
    if present:
        frame = frame.rename({field: factor_id for factor_id, field in present.items()})
    for factor_id in missing:
        frame = frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(factor_id))
    frame = frame.select(["symbol", "date", *FACTOR_IDS]).sort(["symbol", "date"])
    if frame.select(["symbol", "date"]).is_duplicated().any():
        raise RuntimeError("v4 factor frame 存在重复 symbol/date")
    return frame, {
        "missing_factor_fields": missing,
        "rows": int(frame.height),
        "dates": int(frame["date"].n_unique()),
    }


def _build_base_panel(root: Path = ROOT) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """构建 R587C 口径的 symbol×date 基础面板（不含 label）。"""
    membership = R581._load_membership(root)
    prices, price_evidence = R581.build_price_panel(membership)
    factors, factor_evidence = _load_v4_factor_frame(root)
    panel = (
        prices.drop("forward_return_5d", strict=False)
        .join(membership, on=["symbol", "date"], how="inner")
        .join(factors, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    duplicates = panel.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("R603 基础面板存在重复 symbol/date")
    return panel, membership, {
        "price_panel": price_evidence,
        "factor_frame": factor_evidence,
        "panel_rows": int(panel.height),
        "panel_dates": int(panel["date"].n_unique()),
        "panel_symbols": int(panel["symbol"].n_unique()),
    }


def _build_horizon_panel(base: pl.DataFrame, horizon: int) -> pl.DataFrame:
    panel = add_forward_return_label(base, horizon=horizon, price_column="close")
    return assign_research_window(panel, _window(horizon))


def _candidate_coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    return R576._candidate_coverage(panel, factor_id)


def _ic_series(
    panel: pl.DataFrame,
    factor_id: str,
    horizon: int,
    *,
    window: str,
) -> pl.DataFrame:
    if window == "selection":
        frame = panel.filter(pl.col("_research_window").is_in(["train", "validation"]))
    elif window == "recent":
        frame = panel.filter(pl.col("_research_window") == "recent")
    else:
        raise ValueError(f"unknown IC window: {window}")
    return_col = f"forward_return_{horizon}d"
    frame = frame.filter(
        pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
        & pl.col(return_col).is_not_null()
        & pl.col(return_col).is_finite()
    )
    return calculate_rank_ic(
        frame, factor_id, return_col, minimum=MINIMUM_CROSS_SECTION
    )


def _macro_coverage(macro_daily: pl.DataFrame, macro_id: str) -> dict[str, Any]:
    valid = (
        macro_daily.select("date", pl.col(macro_id).alias("value"))
        .filter(pl.col("value").is_not_null())
        .sort("date")
    )
    first = valid["date"].min() if valid.height else None
    last = valid["date"].max() if valid.height else None
    return {
        "macro_id": macro_id,
        "valid_dates": int(valid.height),
        "first_valid_date": str(first) if first is not None else None,
        "last_valid_date": str(last) if last is not None else None,
        "covers_selection_end": bool(last is not None and last >= VALIDATION_END),
        "stale7_recent": bool(macro_id in STALE7_RECENT),
    }


def _state_training_count(macro_daily: pl.DataFrame, macro_id: str) -> int:
    train = (
        macro_daily.select(
            "date", pl.col(macro_id).cast(pl.Float64).shift(1).alias("_state_value")
        )
        .filter((pl.col("date") >= START) & (pl.col("date") <= TRAIN_END))
        .drop_nulls("_state_value")
    )
    return int(train.height)


def _recent_stats(ic: pl.DataFrame, states: pl.DataFrame) -> dict[str, Any]:
    merged = (
        ic.select("date", "ic")
        .join(states.select("date", "_high"), on="date", how="inner")
        .drop_nulls(["ic", "_high"])
        .sort("date")
    )
    n_low = int((merged["_high"] == 0).sum())
    n_high = int((merged["_high"] == 1).sum())
    if not merged.height or n_low == 0 or n_high == 0:
        return {
            "n_dates": int(merged.height),
            "n_low": n_low,
            "n_high": n_high,
            "mean_ic_low": None,
            "mean_ic_high": None,
            "ic_diff": None,
        }
    mean_low = float(merged.filter(pl.col("_high") == 0)["ic"].mean())
    mean_high = float(merged.filter(pl.col("_high") == 1)["ic"].mean())
    return {
        "n_dates": int(merged.height),
        "n_low": n_low,
        "n_high": n_high,
        "mean_ic_low": round(mean_low, 6),
        "mean_ic_high": round(mean_high, 6),
        "ic_diff": round(mean_high - mean_low, 6),
    }


def _empty_block_result(block_size: int) -> dict[str, Any]:
    return {
        "n_dates": 0,
        "n_low": 0,
        "n_high": 0,
        "pass_sample": False,
        "mean_ic_low": None,
        "mean_ic_high": None,
        "ic_diff": None,
        "block_perm_p": None,
        "block_size": block_size,
    }


def _pair_seed(macro_id: str, factor_id: str, horizon: int, block_size: int) -> int:
    raw = f"{RESEARCH_ID}|{macro_id}|{factor_id}|{horizon}|{block_size}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def _load_horizon5_confirmed() -> list[dict[str, Any]]:
    verify_sidecar(R577A_RESULT)
    payload = json.loads(R577A_RESULT.read_text(encoding="utf-8"))
    rows = (payload.get("metrics") or {}).get("confirmed_finalists") or []
    if len(rows) != 73:
        raise RuntimeError(f"R577A confirmed finalist count changed: {len(rows)}")
    return rows


def _r576_overlap(finalists: list[dict[str, Any]]) -> dict[str, Any]:
    confirmed = _load_horizon5_confirmed()
    horizon5_pairs = {(row["macro_id"], row["factor_id"]) for row in confirmed}
    matched = []
    for row in finalists:
        key = (row["macro_id"], row["factor_id"])
        if key in horizon5_pairs:
            matched.append(
                {
                    "macro_id": row["macro_id"],
                    "factor_id": row["factor_id"],
                    "horizon": row["horizon"],
                    "ic_diff": row["ic_diff"],
                }
            )
    distinct = {
        (row["macro_id"], row["factor_id"])
        for row in matched
    }
    return {
        "r577a_horizon5_confirmed_count": len(confirmed),
        "matched_pair_horizon_count": len(matched),
        "matched_distinct_pair_count": len(distinct),
        "matched_pairs": matched,
        "by_horizon": {
            str(horizon): sum(1 for row in matched if row["horizon"] == horizon)
            for horizon in HORIZONS
        },
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    _verify_binding(root)

    base, _membership, panel_evidence = _build_base_panel(root)
    macro_daily, macro_evidence = _load_v4_macro_daily(root)
    horizons_panels = {horizon: _build_horizon_panel(base, horizon) for horizon in HORIZONS}

    candidate_coverage = {
        horizon: {
            factor_id: _candidate_coverage(horizons_panels[horizon], factor_id)
            for factor_id in FACTOR_IDS
        }
        for horizon in HORIZONS
    }
    ic_series = {
        horizon: {
            factor_id: _ic_series(horizons_panels[horizon], factor_id, horizon, window="selection")
            for factor_id in FACTOR_IDS
        }
        for horizon in HORIZONS
    }
    recent_ic = {
        horizon: {
            factor_id: _ic_series(horizons_panels[horizon], factor_id, horizon, window="recent")
            for factor_id in FACTOR_IDS
        }
        for horizon in HORIZONS
    }

    macro_coverage = {macro_id: _macro_coverage(macro_daily, macro_id) for macro_id in MACROS}
    for macro_id in MACROS:
        macro_coverage[macro_id]["state_training_values"] = _state_training_count(
            macro_daily, macro_id
        )

    macro_states: dict[str, pl.DataFrame] = {}
    macro_gaps: list[dict[str, Any]] = []
    for macro_id in MACROS:
        states = R576.state_frame(
            macro_daily,
            macro_id,
            start=START,
            train_end=TRAIN_END,
            minimum_dates=MIN_DATES_PER_STATE,
        )
        if states.is_empty():
            macro_gaps.append(
                {
                    "macro_id": macro_id,
                    "reason": "v4 缺失或训练窗口非空 T-1 值不足 100",
                    **macro_coverage[macro_id],
                }
            )
            continue
        if states.height != states["date"].n_unique():
            raise RuntimeError(f"R603 state frame 不是一行/日: {macro_id}")
        macro_states[macro_id] = states

    data_gap_macros = {row["macro_id"] for row in macro_gaps}

    pair_rows: list[dict[str, Any]] = []
    for horizon in HORIZONS:
        for macro_id in MACROS:
            data_gap = macro_id in data_gap_macros
            for factor_id in FACTOR_IDS:
                coverage = candidate_coverage[horizon][factor_id]
                coverage_ok = (
                    int(coverage["valid_dates_ge_30"]) >= MINIMUM_VALID_DATES
                    and float(coverage["median_cross_section"]) >= MINIMUM_CROSS_SECTION
                )
                if data_gap:
                    primary = _empty_block_result(PRIMARY_BLOCK_SIZE)
                    sensitivity = {
                        str(size): _empty_block_result(size)
                        for size in SENSITIVITY_BLOCK_SIZES
                    }
                    recent = {
                        "n_dates": 0,
                        "n_low": 0,
                        "n_high": 0,
                        "mean_ic_low": None,
                        "mean_ic_high": None,
                        "ic_diff": None,
                    }
                else:
                    states = macro_states[macro_id]
                    primary = R577.block_permutation_test(
                        ic_series[horizon][factor_id],
                        states,
                        block_size=PRIMARY_BLOCK_SIZE,
                        permutations=PERMUTATIONS,
                        seed=_pair_seed(
                            macro_id, factor_id, horizon, PRIMARY_BLOCK_SIZE
                        ),
                    )
                    sensitivity = {
                        str(size): R577.block_permutation_test(
                            ic_series[horizon][factor_id],
                            states,
                            block_size=size,
                            permutations=PERMUTATIONS,
                            seed=_pair_seed(macro_id, factor_id, horizon, size),
                        )
                        for size in SENSITIVITY_BLOCK_SIZES
                    }
                    recent = _recent_stats(recent_ic[horizon][factor_id], states)
                diff = primary.get("ic_diff")
                row = {
                    "macro_id": macro_id,
                    "factor_id": factor_id,
                    "horizon": horizon,
                    "status": "data_gap" if data_gap else "tested",
                    "data_gap": data_gap,
                    "coverage": coverage,
                    "coverage_gate": bool(coverage_ok),
                    "n_gate": bool(
                        int(primary["n_low"]) >= MIN_DATES_PER_STATE
                        and int(primary["n_high"]) >= MIN_DATES_PER_STATE
                    ),
                    **primary,
                    "ic_diff_sign": (
                        None
                        if diff is None
                        else ("positive" if float(diff) > 0 else ("negative" if float(diff) < 0 else "zero"))
                    ),
                    "direction": (
                        None
                        if diff is None
                        else ("high_state_better" if float(diff) > 0 else "low_state_better")
                    ),
                    "sensitivity": sensitivity,
                    "recent": recent,
                }
                pair_rows.append(row)

    # 固定 702 pair BH 家族：缺失/不可检验 pair 以 p=1.0 留在分母中。
    pair_bh_inputs = [
        float(row["block_perm_p"]) if row["block_perm_p"] is not None else 1.0
        for row in pair_rows
    ]
    pair_q_values = stats_v2.bh_fdr_qvalues(pair_bh_inputs)
    for row, q in zip(pair_rows, pair_q_values, strict=True):
        row["block_pair_q"] = float(q)

    # 固定 54 个 (macro, horizon) cell：p=min(1, 13 * min(pair_p))，再 BH over 54。
    cell_rows: list[dict[str, Any]] = []
    for horizon in HORIZONS:
        for macro_id in MACROS:
            rows = [
                row
                for row in pair_rows
                if row["horizon"] == horizon and row["macro_id"] == macro_id
            ]
            ps = [
                float(row["block_perm_p"]) if row["block_perm_p"] is not None else 1.0
                for row in rows
            ]
            cell_p = min(1.0, float(len(rows)) * min(ps)) if ps else 1.0
            cell_rows.append(
                {
                    "macro_id": macro_id,
                    "horizon": horizon,
                    "cell_p": round(cell_p, 8),
                    "n_pairs": len(rows),
                    "n_tested": sum(1 for row in rows if row["status"] == "tested"),
                }
            )
    cell_q_values = stats_v2.bh_fdr_qvalues([row["cell_p"] for row in cell_rows])
    cell_q = {
        (row["macro_id"], row["horizon"]): float(q)
        for row, q in zip(cell_rows, cell_q_values, strict=True)
    }
    for row in cell_rows:
        row["cell_q"] = round(cell_q[(row["macro_id"], row["horizon"])], 8)

    cell_by_key = {(row["macro_id"], row["horizon"]): row for row in cell_rows}
    for row in pair_rows:
        cell = cell_by_key[(row["macro_id"], row["horizon"])]
        diff = row.get("ic_diff")
        abs_diff = abs(float(diff)) if diff is not None else None
        row["abs_ic_diff"] = round(abs_diff, 8) if abs_diff is not None else None
        row["cell_p"] = cell["cell_p"]
        row["cell_q"] = cell["cell_q"]
        row["pass_gate"] = bool(
            not row["data_gap"]
            and row["coverage_gate"]
            and row["n_gate"]
            and row["block_pair_q"] is not None
            and float(row["block_pair_q"]) <= MAX_FDR_Q
            and float(row["cell_q"]) <= MAX_FDR_Q
            and abs_diff is not None
            and abs_diff >= MIN_ABS_IC_DIFF
        )

    finalists = [row for row in pair_rows if row["pass_gate"]]
    rejected = [row for row in pair_rows if not row["pass_gate"] and not row["data_gap"]]
    data_gap_pairs = [row for row in pair_rows if row["data_gap"]]

    for cell in cell_rows:
        rows = [
            row
            for row in pair_rows
            if row["horizon"] == cell["horizon"] and row["macro_id"] == cell["macro_id"]
        ]
        passing = [row["factor_id"] for row in rows if row["pass_gate"]]
        tested = [row for row in rows if row["block_perm_p"] is not None]
        best = min(tested, key=lambda row: float(row["block_perm_p"]), default=None)
        cell["passing_pairs"] = passing
        cell["best_pair"] = best["factor_id"] if best else None
        cell["best_pair_p"] = best["block_perm_p"] if best else None

    if finalists:
        conclusion = "admitted_for_research"
    elif data_gap_macros:
        conclusion = "data_gap"
    else:
        conclusion = "rejected"

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "条件 IC 持有期筛查不产生组合路径",
        },
        {
            "status": "not_applicable",
            "reason": "horizon 10/20 是预注册固定网格，不是参数搜索",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R603 standard validation failed: {checked['errors']}")

    candidates_payload: dict[str, Any] = {}
    for horizon in HORIZONS:
        candidates_payload[str(horizon)] = {}
        for factor_id in FACTOR_IDS:
            ic = ic_series[horizon][factor_id]
            candidates_payload[str(horizon)][factor_id] = {
                "coverage": candidate_coverage[horizon][factor_id],
                "ic_series_dates": int(ic.height),
                "ic_mean": round(float(ic["ic"].mean()), 6) if ic.height else None,
            }

    panel_horizon_evidence: dict[str, Any] = {}
    for horizon in HORIZONS:
        diagnostics = window_diagnostics(
            horizons_panels[horizon],
            _window(horizon),
            label_column=f"forward_return_{horizon}d",
        )
        diagnostics["label_non_null_rows"] = int(
            horizons_panels[horizon][f"forward_return_{horizon}d"].is_not_null().sum()
        )
        panel_horizon_evidence[str(horizon)] = diagnostics

    known_limits = [
        "R603 是条件 IC 统计筛查，不是组合回测、收益模拟或交易建议。",
        (
            "horizon 10/20 的前瞻收益与 R576 horizon=5 的标签重叠（同一价格路径），"
            "三组结果不是独立样本，不能视为独立复现。"
        ),
        (
            "R603 复用 R576 的 13 个因子与 27 个宏观状态，因子/宏观选择偏差继承自 R576；"
            "这是持有期维度筛查，不是新因子发现。"
        ),
        "recent 窗口是非独立 OOS 披露，且不参与任何选择或 gate。",
        (
            "七个宏观字段（ah_premium_chg_1m, ah_premium_z, hs300_turnover_z, "
            "margin_safety_z, nh_nl_diff_20d, nh_nl_diff_z, shibor_tightness_z）"
            "在 2026-10-19 后停更（最后有值 2026-10-16）；selection 截止 2025-10-13 "
            "不受影响，recent 披露已标注尾部缺失。"
        ),
        (
            "R581/R587C 价格面板仍带有 PIT 幸存者偏差披露（中位有效横截面约 248/300），"
            "R603 未修复该底层数据限制。"
        ),
        (
            "primary block size=5；horizon 10/20 的标签重叠强于 horizon 5，"
            "block 20/60 仅作敏感性披露，不参与 gate。"
        ),
        (
            "缺失宏观或 state 训练样本不足的 pair 以 p=1.0 保留在固定 702 BH 家族中，"
            "不剔除分母。"
        ),
        "不产生 active version、orders、leverage 或 production enablement。",
    ]

    negative_knowledge = [
        (
            f"{row['macro_id']} x {row['factor_id']} @h{row['horizon']} "
            f"non-admitted (status={row['status']}, ic_diff={row.get('ic_diff')}, "
            f"block_p={row.get('block_perm_p')}, pair_q={row.get('block_pair_q')}, "
            f"cell_q={row.get('cell_q')})"
        )
        for row in pair_rows
        if not row["pass_gate"]
    ]

    overlap = _r576_overlap(finalists)

    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "candidates": candidates_payload,
        "pair_results": pair_rows,
        "cell_summary": cell_rows,
        "macro_summary": {
            macro_id: {
                "macro_id": macro_id,
                "status": "data_gap" if macro_id in data_gap_macros else "tested",
                "data_gap": macro_id in data_gap_macros,
                "coverage": macro_coverage[macro_id],
                "cells": {
                    str(horizon): cell_by_key[(macro_id, horizon)]
                    for horizon in HORIZONS
                },
            }
            for macro_id in MACROS
        },
        "data_gaps": macro_gaps,
        "finalists": finalists,
        "confirmed_count": len(finalists),
        "rejected_count": len(rejected),
        "data_gap_count": len(data_gap_macros),
        "data_gap_pair_count": len(data_gap_pairs),
        "pair_count": len(pair_rows),
        "macro_count": len(MACROS),
        "horizon_count": len(HORIZONS),
        "finalists_by_horizon": {
            str(horizon): sum(1 for row in finalists if row["horizon"] == horizon)
            for horizon in HORIZONS
        },
        "cells_q_le_020": [
            row for row in cell_rows if float(row["cell_q"]) <= MAX_FDR_Q
        ],
        "r576_horizon5_overlap": overlap,
        "panel_evidence": {
            "base_panel": panel_evidence,
            "macro_daily": macro_evidence,
            "horizons": panel_horizon_evidence,
        },
        "standard_validation": receipt,
        "negative_knowledge": negative_knowledge,
        "known_limits": known_limits,
        "conclusion": conclusion,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R603 R576 因子 × 宏观条件的持有期维度筛查（horizon 10/20）",
        "",
        f"> research_type=`{RESEARCH_TYPE}`；纯统计筛查，不是组合收益或交易结论。",
        "> 数据源：`data/ext_data/alt_hs300_v4_2026_12_04/timeseries`（111 字段）。",
        "> 宏观状态：date-level macro_daily -> T-1 shift -> 训练期中位数 low/high；recent 仅披露。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- pair 总数：{payload['pair_count']}（13 factor × 27 macro × 2 horizon）",
        f"- finalist：{payload['confirmed_count']}；"
        f"horizon 10：{payload['finalists_by_horizon']['10']}；"
        f"horizon 20：{payload['finalists_by_horizon']['20']}",
        f"- rejected：{payload['rejected_count']}；data_gap macro：{payload['data_gap_count']}；"
        f"data_gap pair：{payload['data_gap_pair_count']}",
        "",
        "## 窗口诊断",
        "",
        "| horizon | split | first signal | last signal | last label end |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for horizon in HORIZONS:
        wd = payload["panel_evidence"]["horizons"][str(horizon)]
        for split in ("train", "validation", "recent"):
            row = wd["splits"][split]
            lines.append(
                f"| {horizon} | {split} | {row['first_signal_date']} | "
                f"{row['last_signal_date']} | {row['last_label_end']} |"
            )
    lines += [
        "",
        "## (macro, horizon) cell q 摘要（仅列 q <= 0.20）",
        "",
    ]
    cell_rows = [row for row in payload["cell_summary"] if float(row["cell_q"]) <= MAX_FDR_Q]
    if cell_rows:
        lines += [
            "| macro | horizon | cell p | cell q | passing pairs |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
        for row in cell_rows:
            lines.append(
                f"| `{row['macro_id']}` | {row['horizon']} | {row['cell_p']:.6f} | "
                f"{row['cell_q']:.6f} | "
                f"{', '.join(row['passing_pairs']) if row['passing_pairs'] else '—'} |"
            )
    else:
        lines.append("本轮没有 (macro, horizon) cell 的 q <= 0.20。")
    lines += ["", "## Finalists", ""]
    if payload["finalists"]:
        lines += [
            "| horizon | macro | factor | IC diff(high-low) | sign | block p | pair q | cell q |",
            "| ---: | --- | --- | ---: | --- | ---: | ---: | ---: |",
        ]
        for row in payload["finalists"]:
            lines.append(
                f"| {row['horizon']} | `{row['macro_id']}` | `{row['factor_id']}` | "
                f"{row['ic_diff']:+.6f} | {row['ic_diff_sign']} | "
                f"{row['block_perm_p']:.6f} | {row['block_pair_q']:.6f} | {row['cell_q']:.6f} |"
            )
    else:
        lines.append("本轮没有 pair 通过 |IC diff|、pair BH、cell BH、coverage 与 sample 门禁。")
    lines += ["", "## 与 R576 horizon-5 的 73 对重叠", ""]
    overlap = payload["r576_horizon5_overlap"]
    lines += [
        f"- R577A horizon-5 confirmed：{overlap['r577a_horizon5_confirmed_count']} 对。",
        f"- R603 finalist 中与这 73 对重叠：{overlap['matched_pair_horizon_count']} 个 pair-horizon "
        f"（distinct pair：{overlap['matched_distinct_pair_count']}）；"
        f"horizon 10：{overlap['by_horizon']['10']}；horizon 20：{overlap['by_horizon']['20']}。",
    ]
    if overlap["matched_pairs"]:
        lines += [
            "",
            "| macro | factor | horizon | IC diff |",
            "| --- | --- | ---: | ---: |",
        ]
        for row in overlap["matched_pairs"]:
            lines.append(
                f"| `{row['macro_id']}` | `{row['factor_id']}` | {row['horizon']} | "
                f"{row['ic_diff']:+.6f} |"
            )
    lines += ["", "## Data gaps", ""]
    if payload["data_gaps"]:
        for row in payload["data_gaps"]:
            lines.append(
                f"- `{row['macro_id']}`：{row['reason']}；last non-null `{row['last_valid_date']}`；"
                "p=1.0 保留在 702 BH 家族。"
            )
    else:
        lines.append("- 无宏观 data gap。")
    lines += ["", "## 边界", "", *[f"- {item}" for item in payload["known_limits"]], ""]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "pair_count": payload["pair_count"],
                "macro_count": payload["macro_count"],
                "horizon_count": payload["horizon_count"],
                "confirmed_count": payload["confirmed_count"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "finalists_by_horizon": payload["finalists_by_horizon"],
                "finalists": payload["finalists"],
                "cell_summary_q_le_020": payload["cells_q_le_020"],
                "r576_horizon5_overlap": payload["r576_horizon5_overlap"],
                "selection_uses_recent": False,
                "protocol": payload["design"]["protocol"],
            },
            "metrics": {
                "design": payload["design"],
                "candidates": payload["candidates"],
                "pair_results": payload["pair_results"],
                "cell_summary": payload["cell_summary"],
                "macro_summary": payload["macro_summary"],
                "data_gaps": payload["data_gaps"],
                "panel_evidence": payload["panel_evidence"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
                "known_limits": payload["known_limits"],
            },
            "source_result_hashes": [
                sha256(R576_RUNNER),
                sha256(R577_RUNNER),
                sha256(R587C_RUNNER),
                sha256(R577A_RESULT),
                _tree_hash(V4_TIMESERIES),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r603_macro_conditional_horizon_screen_published",
    )
    return published.__dict__


def _coverage_only(root: Path = ROOT) -> dict[str, Any]:
    """冻结前覆盖诊断：只读覆盖与 state 样本，不计算任何 IC。"""
    base, _membership, panel_evidence = _build_base_panel(root)
    macro_daily, macro_evidence = _load_v4_macro_daily(root)
    output: dict[str, Any] = {
        "research_id": RESEARCH_ID,
        "factor_ids": list(FACTOR_IDS),
        "macros": list(MACROS),
        "horizons": list(HORIZONS),
        "base_panel": panel_evidence,
        "macro_daily": macro_evidence,
        "factor_coverage": {},
        "macro_coverage": {},
    }
    for horizon in HORIZONS:
        panel = _build_horizon_panel(base, horizon)
        output["factor_coverage"][str(horizon)] = {
            factor_id: _candidate_coverage(panel, factor_id) for factor_id in FACTOR_IDS
        }
    for macro_id in MACROS:
        coverage = _macro_coverage(macro_daily, macro_id)
        states = R576.state_frame(
            macro_daily,
            macro_id,
            start=START,
            train_end=TRAIN_END,
            minimum_dates=MIN_DATES_PER_STATE,
        )
        coverage["state_training_values"] = _state_training_count(macro_daily, macro_id)
        coverage["state_available"] = not states.is_empty()
        output["macro_coverage"][macro_id] = coverage
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--coverage-only", action="store_true")
    args = parser.parse_args()

    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if args.coverage_only:
        print(json.dumps(_coverage_only(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R603 result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published["result_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "pair_count": payload["pair_count"],
                "confirmed_count": payload["confirmed_count"],
                "finalists_by_horizon": payload["finalists_by_horizon"],
                "rejected_count": payload["rejected_count"],
                "data_gap_count": payload["data_gap_count"],
                "data_gap_pair_count": payload["data_gap_pair_count"],
                "cells_q_le_020": [
                    {
                        "macro_id": row["macro_id"],
                        "horizon": row["horizon"],
                        "cell_p": row["cell_p"],
                        "cell_q": row["cell_q"],
                        "passing_pairs": row["passing_pairs"],
                    }
                    for row in payload["cells_q_le_020"]
                ],
                "r576_horizon5_overlap": {
                    "matched_pair_horizon_count": payload["r576_horizon5_overlap"][
                        "matched_pair_horizon_count"
                    ],
                    "matched_distinct_pair_count": payload["r576_horizon5_overlap"][
                        "matched_distinct_pair_count"
                    ],
                    "by_horizon": payload["r576_horizon5_overlap"]["by_horizon"],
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
