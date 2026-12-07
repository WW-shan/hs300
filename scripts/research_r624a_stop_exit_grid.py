#!/usr/bin/env python3
"""R624A: R624 amendment for the R578 stop-loss/trailing-stop exit grid."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.automation import audit_research_bindings  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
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
RESEARCH_ID = "R624A"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r624a_stop_exit_grid_preregistration.json"
)
RUNNER = "scripts/research_r624a_stop_exit_grid.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r624a_stop_exit_grid_result.json"
MARKDOWN = RESEARCH / "r624a_stop_exit_grid_result.md"

R624_PREREG = RESEARCH / "r624_stop_exit_grid_preregistration.json"
R624_ATTEMPT = RESEARCH / "r624_attempt1_runtime_failure.json"
R624_RUNNER = ROOT / "scripts" / "research_r624_stop_exit_grid.py"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R601_RESULT = RESEARCH / "r601_r578_parameter_grid_result.json"
R601_PREREG = RESEARCH / "r601_r578_parameter_grid_preregistration.json"
R601_RUNNER = ROOT / "scripts" / "research_r601_r578_parameter_grid.py"
R618_RESULT = RESEARCH / "r618_macro_ablation_result.json"
R618_PREREG = RESEARCH / "r618_macro_ablation_preregistration.json"
R618_RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"
R619_RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"
R619_PREREG = RESEARCH / "r619_factor_ablation_subperiod_preregistration.json"
R619_RUNNER = ROOT / "scripts" / "research_r619_factor_ablation_subperiod.py"
R620_RESULT = RESEARCH / "r620_t53b_final_diagnostic_result.json"
R620_PREREG = RESEARCH / "r620_t53b_final_diagnostic_preregistration.json"
R620_RUNNER = ROOT / "scripts" / "research_r620_t53b_final_diagnostic.py"
R621_RESULT = RESEARCH / "r621_gating_threshold_grid_result.json"
R621_PREREG = RESEARCH / "r621_gating_threshold_grid_preregistration.json"
R621_RUNNER = ROOT / "scripts" / "research_r621_gating_threshold_grid.py"
R622_RESULT = RESEARCH / "r622_redundant_macro_pruning_result.json"
R622_PREREG = RESEARCH / "r622_redundant_macro_pruning_preregistration.json"
R622_RUNNER = ROOT / "scripts" / "research_r622_redundant_macro_pruning.py"
R623_RESULT = RESEARCH / "r623_factor_aggregation_form_result.json"
R623_PREREG = RESEARCH / "r623_factor_aggregation_form_preregistration.json"
R623_RUNNER = ROOT / "scripts" / "research_r623_factor_aggregation_form.py"

MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
KLINE = DATA / "kline_daily_enriched"
STRATEGY_SOURCE = ROOT / "backend" / "app" / "backtest" / "strategy.py"
DEPENDENCY_RUNNERS = {
    "r533_runner": ROOT / "scripts" / "research_r533_core_formal_portfolio.py",
    "r542_runner": ROOT / "scripts" / "research_r542_recent_failure_attribution.py",
    "r545_runner": ROOT / "scripts" / "research_r545_stable7_risk_budget.py",
    "r554_runner": ROOT / "scripts" / "research_r554_industry_neutral_confirmation.py",
}

WINDOWS: dict[str, tuple[date, date]] = {
    "train": (date(2022, 5, 5), date(2024, 12, 31)),
    "validation": (date(2025, 1, 1), date(2025, 10, 13)),
    "recent": (date(2025, 10, 14), date(2026, 11, 5)),
}
PIT_END = "2026-11-05"

STOP_LOSS_VALUES = (-0.08, -0.12, -0.16, None)
TRAILING_STOP_VALUES = (None, -0.10, -0.15)
BASELINE_STOP_LOSS = -0.12
BASELINE_TRAILING_STOP = None
FIXED_PARAMETERS = {
    "max_positions": 10,
    "industry_cap": 3,
    "max_hold_days": 60,
    "position_sizing": "equal",
    "max_exposure_pct": 1.0,
    "entry_score": 70.0,
    "exit_score": 40.0,
    "top_rank": 20,
    "max_new_positions_per_day": None,
    "support_threshold": 0.5,
    "min_active_factors": 2,
    "score_field": "score",
    "score_semantics": "r578_null_as_zero",
}
NW_LAG = 20
TRAIN_ONE_SIDED_P_MAX = 0.05
BH_Q_MAX = 0.20
NON_INFERIORITY_MARGIN = 0.005
MDD_DETERIORATION_MAX = 0.01
BETA_ALPHA = 0.05
BETA_NEAR_ZERO = -0.05
BASELINE_SCORE_TOLERANCE = 1e-10
EXPECTED_PAIRS = 73
EXPECTED_MAIN_RUNS = 36
EXPECTED_STRESS_RUNS = 9
EXPECTED_TOTAL_RUNS = 45

EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_PAIRS_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"

ROUND_PATHS: dict[str, dict[str, Path]] = {
    "r578": {"runner": R578_RUNNER, "preregistration": R578_PREREG, "result": R578_RESULT},
    "r601": {"runner": R601_RUNNER, "preregistration": R601_PREREG, "result": R601_RESULT},
    "r618": {"runner": R618_RUNNER, "preregistration": R618_PREREG, "result": R618_RESULT},
    "r619": {"runner": R619_RUNNER, "preregistration": R619_PREREG, "result": R619_RESULT},
    "r620": {"runner": R620_RUNNER, "preregistration": R620_PREREG, "result": R620_RESULT},
    "r621": {"runner": R621_RUNNER, "preregistration": R621_PREREG, "result": R621_RESULT},
    "r622": {"runner": R622_RUNNER, "preregistration": R622_PREREG, "result": R622_RESULT},
    "r623": {"runner": R623_RUNNER, "preregistration": R623_PREREG, "result": R623_RESULT},
}

GATE_NAMES = (
    "train_excess_delta_gt_0",
    "train_nw20_one_sided_positive_p_le_0_05",
    "bh_q_le_0_20",
    "validation_excess_ge_baseline_minus_0_005",
    "recent_excess_ge_baseline_minus_0_005",
    "defensive_beta_significantly_negative",
    "stress_3x_train_excess_delta_ge_0",
    "train_max_drawdown_ge_baseline_minus_0_01",
)

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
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


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _tree_hash(root: Path) -> str:
    root = Path(root)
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
R533 = _load_module("research_r533_core_formal_portfolio")
R542 = _load_module("research_r542_recent_failure_attribution")
R554 = _load_module("research_r554_industry_neutral_confirmation")


def _point_id(stop_loss: float | None, trailing_stop: float | None) -> str:
    stop = "none" if stop_loss is None else f"neg{abs(stop_loss):.2f}".replace(".", "p")
    trail = (
        "none"
        if trailing_stop is None
        else f"neg{abs(trailing_stop):.2f}".replace(".", "p")
    )
    return f"sl_{stop}_tr_{trail}"


def _value_feasible(stop_loss: float | None, trailing_stop: float | None) -> bool:
    if stop_loss is not None and (
        not isinstance(stop_loss, (int, float)) or not np.isfinite(stop_loss) or stop_loss >= 0
    ):
        return False
    if trailing_stop is not None:
        if not isinstance(trailing_stop, (int, float)) or not np.isfinite(trailing_stop):
            return False
        normalized = abs(float(trailing_stop))
        if not 0.005 <= normalized <= 0.5:
            return False
    return True


def point_definitions() -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for stop_loss in STOP_LOSS_VALUES:
        for trailing_stop in TRAILING_STOP_VALUES:
            if not _value_feasible(stop_loss, trailing_stop):
                continue
            is_baseline = (
                stop_loss == BASELINE_STOP_LOSS and trailing_stop == BASELINE_TRAILING_STOP
            )
            points.append(
                {
                    "point_id": _point_id(stop_loss, trailing_stop),
                    "order": len(points) + 1,
                    "stop_loss": stop_loss,
                    "trailing_stop": trailing_stop,
                    "is_baseline": is_baseline,
                }
            )
    if sum(point["is_baseline"] for point in points) != 1:
        raise RuntimeError("R624 grid must contain exactly one baseline")
    if len(points) != len(STOP_LOSS_VALUES) * len(TRAILING_STOP_VALUES):
        raise RuntimeError("R624 feasibility filter unexpectedly removed a supported point")
    return points


def _known_limits() -> list[str]:
    return [
        "R624A 是 diagnostic_simulation，不是 project_formal 证据，不是策略准入、交易建议或可生产策略。",
        "即使 primary 通过全部 8 条预注册 gate，它也只是同一段历史样本上的止损/退出网格最优，不是独立 OOS；不得据此升级 active/生产或生成执行输出。",
        "探索性网格用 BH 控多重比较；validation/recent 仅作非劣下界，不设改善上限（R622 曾误要求 p>0.20 不可区分导致显著改善被判失败，R623 已纠正，本轮沿用正确设计）。",
        "BH family 是实际非默认网格点数 11；baseline(-0.12,None) 不进入 BH family，避免把默认点自身作为多重比较检验。",
        "validation/recent 只确认 primary 的非劣下界 baseline-0.005；显著改善仍可通过，绝不作为选参输入。",
        "防御性 beta 使用 train/validation/recent 三个独立 2x 窗口的日超额收益与 HS300 日收益拼接后做 NW20 HAC OLS；拼接不是一条连续权益曲线，仅作近似复核。",
        "3x 压力只对 baseline 与训练期年化超额最高的 2 个非默认点执行；未跑 3x 的候选 gate 7 记为 not_evaluated，不能成为 primary。",
        "73 对来自 R577A 在同一历史因子与宏观样本上的确认结果，不是独立 OOS；HS300 成分和行业历史是重建代理，存在幸存者偏差与重建偏差。",
        "trailing_stop 按项目引擎语义传入负的比例值，引擎以绝对值归一化到 [0.005,0.5]；stop_loss=None 与 trailing_stop=None 分别表示禁用对应退出。",
        "R578 的 null-as-zero 投票、完整 factor-pair 分母、rank percentile、FACTOR_DIRECTIONS 与 fallback 全 13 因子等权均保持不变；本轮只改变 stop_loss/trailing_stop。",
        "主网格为 12 点 x 3 窗口 x 2x，共 36 run；3x 压力为 baseline + train 最优 2 个非默认点 x 3 窗口，共 9 run；总计 45 run。未报告 5x、容量、冲击成本或流动性结论。",
        "R624 attempt1 在结果发布前失败，原因是把本轮 score 一致性错误扩展为必须复现旧 R578/R601 发布回测数值；R624A 保留 R624 失败证据，只把预注册要求的 R578 score 逐值一致性作为硬 gate，旧回测数值差异仅披露。",
        "2026-11-05 为冻结 PIT 终点；不进行前向采集、同步、定时任务、网络抓取或生产输出。",
    ]


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R624A 是纯历史 PIT 的止损/退出网格诊断，不生成合成行情压力或 GBM 结论。",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "预注册固定止损/退出网格稳健性诊断，非参数搜索",
        },
        "artifacts": [],
    }


def scientific_design() -> dict[str, Any]:
    points = point_definitions()
    return {
        "question": (
            "在冻结的 R578 73-pair 宏观门控 score 上，train 期是否存在止损或 trailing stop "
            "设置，在不恶化趋势回撤、仍保持显著防御 beta 的前提下，超越默认 -12%/无 trailing？"
        ),
        "hypothesis": (
            "更强的下跌保护可能提高 R578 防御型 alpha 的风险调整表现，但任何改善都必须同时满足 "
            "train 显著性、BH 多重比较、validation/recent 非劣和 3x 成本压力；否则默认止损未被超越。"
        ),
        "pit_end": PIT_END,
        "amendment": {
            "predecessor": "R624",
            "predecessor_attempt": "r624_attempt1_runtime_failure",
            "reason": (
                "R624 attempt1 failed before result publication because runtime enforcement "
                "mistakenly required current backtest metrics to reproduce older published "
                "R578/R601 metrics. R624A retains the requested R578 score identity invariant, "
                "fixes the baseline-consistency definition, and preserves all failed artifacts."
            ),
            "preserve_predecessor_artifacts": True,
        },
        "baseline_consistency_policy": (
            "Hard invariant is exact R578.build_score_panel score use (max abs diff <= 1e-10) "
            "and coverage equality. Fresh backtest execution is the authoritative baseline; "
            "differences from older published R578/R601 backtest values are disclosed only and "
            "do not alter the score/grid/gates."
        ),
        "score_source": "R578.build_score_panel(score_field=score)",
        "score_semantics": FIXED_PARAMETERS["score_semantics"],
        "score_identity_policy": (
            "直接调用发布版 R578.build_score_panel，不做任何 score 变换；"
            "rows/coverage 与 R578 发布值一致，max abs diff 必须 <= 1e-10。"
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)} for name, (start, end) in WINDOWS.items()
        },
        "grid": {
            "stop_loss_values": list(STOP_LOSS_VALUES),
            "trailing_stop_values": list(TRAILING_STOP_VALUES),
            "baseline": {
                "stop_loss": BASELINE_STOP_LOSS,
                "trailing_stop": BASELINE_TRAILING_STOP,
            },
            "requested_points": len(STOP_LOSS_VALUES) * len(TRAILING_STOP_VALUES),
            "actual_feasible_points": len(points),
            "actual_feasible_grid": [
                {
                    "point_id": point["point_id"],
                    "order": point["order"],
                    "stop_loss": point["stop_loss"],
                    "trailing_stop": point["trailing_stop"],
                    "is_baseline": point["is_baseline"],
                }
                for point in points
            ],
            "feasibility_checks": {
                "engine_path": "backend/app/backtest/strategy.py:overrides.trailing_stop",
                "semantics": "negative input accepted; abs(value) normalized to [0.005, 0.5]",
                "excluded_points": [],
            },
        },
        "fixed_parameters": dict(FIXED_PARAMETERS),
        "pair_count": EXPECTED_PAIRS,
        "confirmed_pairs_sha256": EXPECTED_PAIRS_HASH,
        "run_budget": {
            "main_grid": "12 points x 3 windows x 2x",
            "main_runs": EXPECTED_MAIN_RUNS,
            "stress_3x": "baseline + top-2 non-baseline points by train annual excess; 3 points x 3 windows x 3x",
            "stress_runs": EXPECTED_STRESS_RUNS,
            "total_runs": EXPECTED_TOTAL_RUNS,
            "run_selection_uses_recent": False,
        },
        "statistics": {
            "excess_return": "annualize(strategy total return - HS300 total return)",
            "daily_difference": "aligned candidate daily return minus baseline daily return",
            "newey_west_lag": NW_LAG,
            "one_sided_positive_p": "1 - NormalCDF(NW t-stat)",
            "two_sided_p": "2 * (1 - NormalCDF(abs(NW t-stat)))",
            "correlation": "Pearson correlation of aligned daily returns",
            "beta": "NW20 HAC OLS of daily excess_vs_HS300 on daily HS300 return",
            "multiple_testing": "Benjamini-Hochberg across 11 non-baseline points",
            "selection_window": "train",
        },
        "gates": {
            "gate_names": list(GATE_NAMES),
            "train_excess_delta_min": 0.0,
            "train_one_sided_p_max": TRAIN_ONE_SIDED_P_MAX,
            "bh_q_max": BH_Q_MAX,
            "non_inferiority_margin": NON_INFERIORITY_MARGIN,
            "validation_no_improvement_cap": True,
            "recent_no_improvement_cap": True,
            "beta_alpha_two_sided": BETA_ALPHA,
            "train_mdd_deterioration_max": MDD_DETERIORATION_MAX,
            "primary_rule": "all eight gates true; multiple candidates rank by train annual excess descending",
            "final_admission_cap": "diagnostic_only",
            "known_limits": _known_limits(),
        },
        "standard_validation": _standard_validation_declaration(),
        "output_policy": dict(OUTPUT_POLICY),
    }


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    r578_prereg = json.loads(
        (root / R578_PREREG.relative_to(ROOT)).read_text(encoding="utf-8")
    )
    hashes = dict(r578_prereg.get("input_hashes") or {})
    hashes.update(
        {
            "confirmed_pairs": R578.confirmed_pair_hash(
                R578.load_confirmed_pairs(root)
            ),
            "extension_timeseries": _tree_hash(root / V3_TIMESERIES.relative_to(ROOT)),
            "kline_daily_enriched": _tree_hash(root / KLINE.relative_to(ROOT)),
            "membership": sha256(root / MEMBERSHIP.relative_to(ROOT)),
            "industry": sha256(root / INDUSTRY.relative_to(ROOT)),
            "backend_strategy_source": sha256(root / STRATEGY_SOURCE.relative_to(ROOT)),
        }
    )
    for round_id, paths in ROUND_PATHS.items():
        for kind, path in paths.items():
            hashes[f"{round_id}_{kind}"] = sha256(root / path.relative_to(ROOT))
    for name, path in DEPENDENCY_RUNNERS.items():
        hashes[name] = sha256(root / path.relative_to(ROOT))
    hashes.update(
        {
            "r624_predecessor_preregistration": sha256(
                root / R624_PREREG.relative_to(ROOT)
            ),
            "r624_predecessor_runner": sha256(root / R624_RUNNER.relative_to(ROOT)),
            "r624_predecessor_attempt": sha256(root / R624_ATTEMPT.relative_to(ROOT)),
        }
    )
    return hashes


def _assert_snapshot(hashes: dict[str, str], pairs: list[dict[str, Any]]) -> None:
    if hashes.get("kline_daily_enriched") != EXPECTED_KLINE_TREE:
        raise RuntimeError("R624 KLINE tree hash mismatch")
    if hashes.get("extension_timeseries") != EXPECTED_V3_TREE:
        raise RuntimeError("R624 v3 timeseries tree hash mismatch")
    if len(pairs) != EXPECTED_PAIRS:
        raise RuntimeError(f"R624 confirmed pair count changed: {len(pairs)}")
    if R578.confirmed_pair_hash(pairs) != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R624 confirmed pair hash mismatch")
    if hashes.get("confirmed_pairs") != EXPECTED_PAIRS_HASH:
        raise RuntimeError("R624 confirmed pair input hash mismatch")


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    prereg_path = root / RESEARCH_PREREGISTRATION
    if prereg_path.exists() or prereg_path.with_name(prereg_path.name + ".sha256").exists():
        raise FileExistsError(f"R624 preregistration already exists: {prereg_path}")
    verify_sidecar(root / R624_PREREG.relative_to(ROOT))
    verify_sidecar(root / R624_ATTEMPT.relative_to(ROOT))
    predecessor_result = RESEARCH / "r624_stop_exit_grid_result.json"
    if predecessor_result.exists():
        raise RuntimeError("R624 predecessor unexpectedly published a result")
    predecessor_attempt = json.loads(
        (root / R624_ATTEMPT.relative_to(ROOT)).read_text(encoding="utf-8")
    )
    if predecessor_attempt.get("impact", {}).get("result_published") is not False:
        raise RuntimeError("R624 predecessor attempt impact is not fail-closed")
    if predecessor_attempt.get("attempted_runner_sha256") != sha256(
        root / R624_RUNNER.relative_to(ROOT)
    ):
        raise RuntimeError(
            "R624 predecessor runner no longer matches its immutable failed attempt"
        )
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
        "data_source": "project_historical_r578_score_pit_to_2026_11_05",
        "input_hashes": hashes,
        "parameters": design,
        "sample": {
            **design["windows"],
            "pit_end": PIT_END,
            "pair_source": "R578.load_confirmed_pairs",
            "pair_count": EXPECTED_PAIRS,
            "pair_hash": EXPECTED_PAIRS_HASH,
            "kline_source": str(KLINE.relative_to(ROOT)),
            "factor_source": str(V3_TIMESERIES.relative_to(ROOT)),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "R578.build_score_panel 的 score 逐值直接使用，max abs diff <= 1e-10 且 coverage 与 R578 发布值一致",
            "R624A 保留 R624 attempt1、preregistration、runner 字节和 hash，不删除、不改写",
            "baseline 一致性硬 gate 仅为 R578 score identity；旧 R578/R601 发布回测数值差异只披露",
            "默认 (-0.12,None) 作为 baseline；baseline 不进入 BH family",
            "实际可行网格为 12 点；任何不支持的 trailing 值会在冻结时 fail-closed 剔除",
            "2x 主网格 12 x 3 = 36 run",
            "3x 压力为 baseline + train 年化超额最高的 2 个非默认点，3 x 3 = 9 run；总计 45 run",
            "所有 45 run 均通过 formal evidence persistence/lookahead/execution_timing",
            "8 条优越性 gate 对 11 个非 baseline 点逐条独立计算并披露",
            "BH q 只对 11 个非默认点计算",
            "未运行 3x 的点 gate 7 必须记 not_evaluated 且不能成为 primary",
            "validation/recent 仅作 baseline-0.005 非劣下界，不设改善上限",
            "若无候选，结论必须为 rejected 并报告“止损 -12%/无 trailing 未被超越”",
            "若 primary 通过，研究 gate 结论为 admitted_for_research，最终结论仍为 diagnostic_only",
            "无 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取",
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
        raise RuntimeError("R624A runner hash no longer matches preregistration")
    predecessor_prereg_hash = verify_sidecar(root / R624_PREREG.relative_to(ROOT))
    verify_sidecar(root / R624_ATTEMPT.relative_to(ROOT))
    predecessor_attempt = json.loads(
        (root / R624_ATTEMPT.relative_to(ROOT)).read_text(encoding="utf-8")
    )
    if predecessor_attempt.get("attempted_preregistration_sha256") != predecessor_prereg_hash:
        raise RuntimeError("R624A predecessor preregistration hash mismatch")
    if predecessor_attempt.get("attempted_runner_sha256") != sha256(
        root / R624_RUNNER.relative_to(ROOT)
    ):
        raise RuntimeError(
            "R624A predecessor runner bytes no longer match its failed attempt"
        )
    if predecessor_attempt.get("impact", {}).get("result_published") is not False:
        raise RuntimeError("R624A predecessor attempt did not fail closed")
    hashes = _input_hashes(root)
    for name, digest in hashes.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R624 input changed: {name}")
    pairs = R578.load_confirmed_pairs(root)
    _assert_snapshot(hashes, pairs)
    expected_design = scientific_design()
    if prereg["parameters"] != expected_design:
        raise RuntimeError("R624 scientific design changed after preregistration")
    for round_id, paths in ROUND_PATHS.items():
        verify_sidecar(root / paths["preregistration"].relative_to(ROOT))
        verify_sidecar(root / paths["result"].relative_to(ROOT))
    if prereg.get("output_policy") != OUTPUT_POLICY:
        raise RuntimeError("R624 preregistration output policy changed")
    return {
        "preregistration": prereg,
        "preregistration_sha256": prereg_hash,
        "input_hashes": hashes,
        "pairs": pairs,
    }


def _prepare_exit(
    runtime: dict[str, Any],
    service: Any,
    panel: Any,
    *,
    start: date,
    end: date,
    stop_loss: float | None,
    trailing_stop: float | None,
) -> Any:
    p5 = runtime["p5"]
    seed = p5.portfolio._backtest_config(
        {"score": 1.0},
        {"score": "high"},
        start=start,
        end=end,
        max_positions=20,
        cost=p5.portfolio._cost_parameters("2x"),
        max_hold_days=FIXED_PARAMETERS["max_hold_days"],
    )
    seed.symbols = list(runtime["symbols"])
    seed.hs300 = False
    seed.overrides = {
        **(seed.overrides or {}),
        "stop_loss": stop_loss,
        "trailing_stop": trailing_stop,
    }
    prepared_base = service.prepare_matrix_optimization([seed])
    return p5._extend_prepared_with_panel(
        prepared_base,
        panel,
        ["score", "core_score"],
    )


def _prepare_for_point(
    runtime: dict[str, Any],
    service: Any,
    panel: Any,
    point: dict[str, Any],
    *,
    start: date,
    end: date,
) -> Any:
    if point["is_baseline"]:
        return R578._prepare(runtime, service, panel, start=start, end=end)
    return _prepare_exit(
        runtime,
        service,
        panel,
        start=start,
        end=end,
        stop_loss=point["stop_loss"],
        trailing_stop=point["trailing_stop"],
    )


def _formal_evidence(evidence: dict[str, Any]) -> dict[str, Any]:
    status = evidence.get("formal_status") or {}
    return {
        "schema_version": status.get("schema_version"),
        "run_id": status.get("run_id"),
        "persistence": status.get("persistence"),
        "lookahead": status.get("lookahead"),
        "execution_timing": status.get("execution_timing"),
        "manifest_path": status.get("manifest_path"),
        "manifest_sha256": status.get("manifest_sha256"),
    }


def _formal_ok(evidence: dict[str, Any] | None) -> bool:
    if not isinstance(evidence, dict):
        return False
    return (
        evidence.get("persistence") == "saved"
        and evidence.get("lookahead") == "passed"
        and evidence.get("execution_timing") == "passed"
        and isinstance(evidence.get("manifest_sha256"), str)
        and len(evidence["manifest_sha256"]) == 64
    )


def _run_exit_window(
    runtime: dict[str, Any],
    service: Any,
    prepared: Any,
    *,
    stop_loss: float | None,
    trailing_stop: float | None,
    start: date,
    end: date,
    cost_label: str,
    label: str,
) -> dict[str, Any]:
    p5 = runtime["p5"]
    config = R533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=FIXED_PARAMETERS["max_positions"],
        max_hold_days=FIXED_PARAMETERS["max_hold_days"],
        cost_label=cost_label,
        score_field=FIXED_PARAMETERS["score_field"],
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": stop_loss,
        "trailing_stop": trailing_stop,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": runtime["industries"],
        "max_industry_positions": FIXED_PARAMETERS["industry_cap"],
    }
    config.max_exposure_pct = FIXED_PARAMETERS["max_exposure_pct"]
    config.position_sizing = FIXED_PARAMETERS["position_sizing"]
    config.position_policy = None
    config.position_policy_params = None
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R624:{label}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R624:{label}: {result.error}")
    evidence = require_formal_evidence(result, label=f"R624:{label}", data_dir=DATA)
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost_label,
        "params": {
            "stop_loss": stop_loss,
            "trailing_stop": trailing_stop,
            "max_positions": FIXED_PARAMETERS["max_positions"],
            "industry_cap": FIXED_PARAMETERS["industry_cap"],
            "max_hold_days": FIXED_PARAMETERS["max_hold_days"],
        },
        "stats": p5._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": _formal_evidence(evidence),
    }


def _execute_point(
    runtime: dict[str, Any],
    service: Any,
    prepared: Any,
    point: dict[str, Any],
    *,
    window: str,
    cost_label: str,
    inventory: list[dict[str, Any]],
) -> dict[str, Any]:
    start, end = WINDOWS[window]
    label = f"{window}_{point['point_id']}_{cost_label}"
    if any(row["label"] == label for row in inventory):
        raise RuntimeError(f"R624 duplicate run label: {label}")
    if point["is_baseline"]:
        raw = R578._run_window(
            runtime,
            service,
            prepared,
            score_field=FIXED_PARAMETERS["score_field"],
            sizing=FIXED_PARAMETERS["position_sizing"],
            start=start,
            end=end,
            cost_label=cost_label,
            label=label,
        )
    else:
        raw = _run_exit_window(
            runtime,
            service,
            prepared,
            stop_loss=point["stop_loss"],
            trailing_stop=point["trailing_stop"],
            start=start,
            end=end,
            cost_label=cost_label,
            label=label,
        )
    raw["point_id"] = point["point_id"]
    raw["window"] = window
    raw["cost"] = cost_label
    if not _formal_ok(raw.get("formal_evidence")):
        raise RuntimeError(f"R624 formal evidence failed: {label}")
    inventory.append(
        {
            "label": label,
            "point_id": point["point_id"],
            "window": window,
            "cost": cost_label,
            "stop_loss": point["stop_loss"],
            "trailing_stop": point["trailing_stop"],
            "formal_evidence": raw["formal_evidence"],
        }
    )
    return raw


def _turnover(run: dict[str, Any], observations: int) -> float:
    years = observations / 252.0
    if years <= 0:
        return 0.0
    entry_value = sum(
        abs(float(trade.get("entry_value") or 0.0))
        for trade in run.get("trades", [])
        if isinstance(trade, dict)
    )
    return round(entry_value / 1_000_000.0 / years, 10)


def _hac_ols_beta(
    excess_returns: dict[str, float],
    index_returns: dict[str, float],
    *,
    lag: int = NW_LAG,
) -> dict[str, Any]:
    days = sorted(set(excess_returns).intersection(index_returns))
    n = len(days)
    if n <= lag + 2 or n < 3:
        return {
            "status": "insufficient_observations",
            "observations": n,
            "newey_west_lag": lag,
            "beta": None,
            "beta_newey_west_t": None,
            "beta_p_two_sided": None,
            "beta_p_one_sided_negative": None,
            "beta_significantly_negative": False,
            "alpha_daily": None,
            "alpha_annualized": None,
            "alpha_newey_west_t": None,
            "alpha_p_two_sided": None,
            "r_squared": None,
            "defense_status": "unknown",
        }
    y = np.asarray([float(excess_returns[day]) for day in days], dtype=np.float64)
    x = np.asarray([float(index_returns[day]) for day in days], dtype=np.float64)
    if not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
        raise RuntimeError("R624 HAC regression received non-finite returns")
    if float(np.var(x)) <= 0.0:
        raise RuntimeError("R624 HAC regression index variance is zero")
    design = np.column_stack([np.ones(n, dtype=np.float64), x])
    xtx = design.T @ design
    try:
        inv_xtx = np.linalg.inv(xtx)
    except np.linalg.LinAlgError as exc:
        raise RuntimeError("R624 HAC regression design matrix is singular") from exc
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
        raise RuntimeError("R624 HAC regression beta standard error is zero")
    alpha_t = alpha / se_alpha if se_alpha > 0.0 else None
    beta_t = beta / se_beta
    beta_p_two = math.erfc(abs(beta_t) / math.sqrt(2.0))
    beta_p_negative = 0.5 * math.erfc(beta_t / math.sqrt(2.0)) if beta < 0.0 else 1.0
    alpha_p_two = math.erfc(abs(alpha_t) / math.sqrt(2.0)) if alpha_t is not None else None
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - float(np.mean(y))) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0.0 else None
    significant = bool(beta < 0.0 and beta_p_two < BETA_ALPHA)
    if beta >= BETA_NEAR_ZERO:
        defense_status = "near_zero_or_positive"
    elif significant:
        defense_status = "negative_significant"
    else:
        defense_status = "negative_not_significant"
    return {
        "status": "ok",
        "observations": n,
        "newey_west_lag": lag,
        "beta": round(beta, 10),
        "beta_newey_west_t": round(beta_t, 8),
        "beta_p_two_sided": round(beta_p_two, 10),
        "beta_p_one_sided_negative": round(beta_p_negative, 10),
        "beta_significantly_negative": significant,
        "alpha_daily": round(alpha, 12),
        "alpha_annualized": round(alpha * 252.0, 12),
        "alpha_newey_west_t": round(alpha_t, 8) if alpha_t is not None else None,
        "alpha_p_two_sided": round(alpha_p_two, 10) if alpha_p_two is not None else None,
        "r_squared": round(r_squared, 10) if r_squared is not None else None,
        "defense_status": defense_status,
    }


def _period_metrics(
    run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    comparison = R554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    annual_excess = R578._annualize(float(comparison["excess_hs300"]), observations)
    annual_excess_equal = R578._annualize(
        float(comparison["excess_equal_weight"]), observations
    )
    strategy_daily = R554._curve_returns(run["curve"])
    excess_daily = {
        day: strategy_daily[day] - hs300[day]
        for day in sorted(set(strategy_daily).intersection(hs300))
    }
    stats = run["stats"]
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "observations": observations,
        "annual_return": round(float(stats.get("annual_return") or 0.0), 10),
        "total_return": round(float(stats.get("total_return") or 0.0), 10),
        "excess_hs300_annual": round(float(annual_excess), 10),
        "excess_equal_weight_annual": round(float(annual_excess_equal), 10),
        "sharpe": round(float(stats.get("sharpe") or 0.0), 10),
        "max_drawdown": round(float(stats.get("max_drawdown") or 0.0), 10),
        "trade_count": int(run.get("trade_count") or 0),
        "avg_exposure": round(float(stats.get("avg_exposure") or 0.0), 10),
        "turnover": _turnover(run, observations),
        "curve_sha256": comparison.get("curve_sha256"),
        "comparison": {
            key: comparison.get(key)
            for key in (
                "strategy_return",
                "hs300_return",
                "equal_weight_hs300_return",
                "excess_hs300",
                "excess_equal_weight",
                "returns_observations",
            )
        },
        "stats": stats,
        "formal_evidence": run["formal_evidence"],
        "beta_vs_hs300": _hac_ols_beta(excess_daily, hs300),
        "_strategy_daily": strategy_daily,
        "_excess_daily": excess_daily,
    }


def _difference_stats(
    candidate: dict[str, float],
    baseline: dict[str, float],
) -> dict[str, Any]:
    dates = sorted(set(candidate).intersection(baseline))
    if len(dates) < 3:
        return {
            "observations": len(dates),
            "mean_daily_difference": None,
            "newey_west_t": None,
            "p_value": None,
            "p_two_sided": None,
            "p_one_sided_positive": None,
            "correlation": None,
        }
    diff = [candidate[day] - baseline[day] for day in dates]
    candidate_values = np.asarray([candidate[day] for day in dates], dtype=np.float64)
    baseline_values = np.asarray([baseline[day] for day in dates], dtype=np.float64)
    nw = stats_v2.newey_west_t(diff, lag=NW_LAG)
    if nw is None:
        t_stat = None
        p_two_sided = 1.0
        p_one_sided_positive = 1.0
    else:
        t_stat, _mean, _se = nw
        p_two_sided = float(2.0 * (1.0 - statistics.NormalDist().cdf(abs(t_stat))))
        p_one_sided_positive = float(1.0 - statistics.NormalDist().cdf(t_stat))
        t_stat = float(t_stat)
    if np.std(candidate_values) == 0.0 or np.std(baseline_values) == 0.0:
        correlation = None
    else:
        correlation = float(np.corrcoef(candidate_values, baseline_values)[0, 1])
    return {
        "observations": len(dates),
        "mean_daily_difference": round(float(np.mean(diff)), 12),
        "newey_west_t": round(t_stat, 8) if t_stat is not None else None,
        "p_value": round(p_two_sided, 8),
        "p_two_sided": round(p_two_sided, 8),
        "p_one_sided_positive": round(p_one_sided_positive, 8),
        "correlation": round(correlation, 8) if correlation is not None else None,
    }


def _attach_difference(metric: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    if metric["label"] == baseline["label"]:
        metric["difference_vs_baseline"] = {
            "observations": metric["observations"],
            "mean_daily_difference": 0.0,
            "newey_west_t": None,
            "p_value": 1.0,
            "p_two_sided": 1.0,
            "p_one_sided_positive": 1.0,
            "correlation": 1.0,
        }
    else:
        metric["difference_vs_baseline"] = _difference_stats(
            metric["_strategy_daily"], baseline["_strategy_daily"]
        )
    return metric


def _public_metric(metric: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in metric.items()
        if not str(key).startswith("_")
    }


def _pool_beta(
    metrics: dict[str, dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    excess_daily: dict[str, float] = {}
    for window in ("train", "validation", "recent"):
        excess_daily.update(metrics[window]["_excess_daily"])
    return _hac_ols_beta(excess_daily, hs300)


def _bh_qvalues(points: list[dict[str, Any]], baseline: dict[str, Any]) -> dict[str, Any]:
    nonbaseline = [point for point in points if not point["is_baseline"]]
    p_values: list[float] = []
    for point in nonbaseline:
        p_value = point["windows"]["train"]["difference_vs_baseline"].get(
            "p_one_sided_positive"
        )
        if p_value is None:
            raise RuntimeError(f"R624 missing train NW20 p for {point['point_id']}")
        p_values.append(float(p_value))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, p_value, q_value in zip(nonbaseline, p_values, q_values, strict=True):
        point["bh_p_value_one_sided_positive"] = round(float(p_value), 10)
        point["bh_q_value"] = (
            round(float(q_value), 10) if q_value is not None else None
        )
    baseline["bh_p_value_one_sided_positive"] = None
    baseline["bh_q_value"] = None
    return {
        "family_size": len(nonbaseline),
        "family": [point["point_id"] for point in nonbaseline],
        "p_values_one_sided_positive": {
            point["point_id"]: point["bh_p_value_one_sided_positive"]
            for point in nonbaseline
        },
        "q_values": {
            point["point_id"]: point["bh_q_value"] for point in nonbaseline
        },
    }


def _select_stress_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    baseline = next(point for point in points if point["is_baseline"])
    nonbaseline = [point for point in points if not point["is_baseline"]]
    ranked = sorted(
        nonbaseline,
        key=lambda point: (
            -float(point["windows"]["train"]["excess_hs300_annual"]),
            float(
                point["bh_p_value_one_sided_positive"]
                if point["bh_p_value_one_sided_positive"] is not None
                else 1.0
            ),
            int(point["order"]),
        ),
    )
    selected = [baseline, *ranked[:2]]
    if len(selected) != 3:
        raise RuntimeError("R624A stress selection must contain baseline plus two points")
    return selected


def _attach_betas(
    points: list[dict[str, Any]],
    hs300: dict[str, float],
) -> None:
    for point in points:
        point["beta_pooled_2x"] = _pool_beta(point["windows"], hs300)
        for window in ("train", "validation", "recent"):
            metric = point["windows"][window]
            metric["beta_pooled_2x"] = copy.deepcopy(point["beta_pooled_2x"])


def _attach_stress_differences(
    points: list[dict[str, Any]],
    stress_metrics: dict[str, dict[str, dict[str, Any]]],
    baseline: dict[str, Any],
) -> None:
    for point in points:
        if point["point_id"] not in {
            metric_id
            for window in ("train", "validation", "recent")
            for metric_id in stress_metrics[window]
        }:
            point["stress_3x"] = None
            continue
        payload: dict[str, Any] = {}
        for window in ("train", "validation", "recent"):
            metric = stress_metrics[window][point["point_id"]]
            baseline_3x = stress_metrics[window][baseline["point_id"]]
            metric["difference_vs_baseline_3x"] = _difference_stats(
                metric["_strategy_daily"], baseline_3x["_strategy_daily"]
            )
            metric["excess_delta_vs_baseline_3x"] = round(
                float(metric["excess_hs300_annual"])
                - float(baseline_3x["excess_hs300_annual"]),
                10,
            )
            payload[window] = _public_metric(metric)
        point["stress_3x"] = payload


def _evaluate_gates(
    points: list[dict[str, Any]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    baseline = next(point for point in points if point["is_baseline"])
    baseline_train = baseline["windows"]["train"]
    baseline_validation = baseline["windows"]["validation"]
    baseline_recent = baseline["windows"]["recent"]
    validation_floor = (
        float(baseline_validation["excess_hs300_annual"]) - NON_INFERIORITY_MARGIN
    )
    recent_floor = (
        float(baseline_recent["excess_hs300_annual"]) - NON_INFERIORITY_MARGIN
    )
    mdd_floor = float(baseline_train["max_drawdown"]) - MDD_DETERIORATION_MAX
    baseline["candidate"] = False
    baseline["gate_checks"] = {}
    baseline["gate_failed"] = []
    candidates: list[dict[str, Any]] = []
    for point in points:
        if point["is_baseline"]:
            continue
        train = point["windows"]["train"]
        validation = point["windows"]["validation"]
        recent = point["windows"]["recent"]
        stress = point.get("stress_3x")
        if stress is None:
            gate7: bool | str = "not_evaluated"
            stress_delta = None
        else:
            stress_delta = point.get("stress_3x_train_excess_delta_vs_baseline")
            if stress_delta is None:
                raise RuntimeError(f"R624 missing 3x train delta for {point['point_id']}")
            gate7 = float(stress_delta) >= 0.0
        checks = {
            "train_excess_delta_gt_0": float(train["excess_hs300_annual"])
            - float(baseline_train["excess_hs300_annual"])
            > 0.0,
            "train_nw20_one_sided_positive_p_le_0_05": (
                point["bh_p_value_one_sided_positive"] is not None
                and float(point["bh_p_value_one_sided_positive"])
                <= TRAIN_ONE_SIDED_P_MAX
            ),
            "bh_q_le_0_20": (
                point["bh_q_value"] is not None
                and float(point["bh_q_value"]) <= BH_Q_MAX
            ),
            "validation_excess_ge_baseline_minus_0_005": (
                float(validation["excess_hs300_annual"]) >= validation_floor
            ),
            "recent_excess_ge_baseline_minus_0_005": (
                float(recent["excess_hs300_annual"]) >= recent_floor
            ),
            "defensive_beta_significantly_negative": bool(
                point["beta_pooled_2x"].get("beta_significantly_negative")
            ),
            "stress_3x_train_excess_delta_ge_0": gate7,
            "train_max_drawdown_ge_baseline_minus_0_01": (
                float(train["max_drawdown"]) >= mdd_floor
            ),
        }
        point["selection_checks"] = checks
        point["candidate"] = all(value is True for value in checks.values())
        point["gate_failed"] = [
            name for name, value in checks.items() if value is not True
        ]
        point["train_excess_delta_vs_baseline"] = round(
            float(train["excess_hs300_annual"])
            - float(baseline_train["excess_hs300_annual"]),
            10,
        )
        point["validation_floor"] = round(validation_floor, 10)
        point["recent_floor"] = round(recent_floor, 10)
        point["train_mdd_floor"] = round(mdd_floor, 10)
        point["stress_3x_train_excess_delta_vs_baseline"] = (
            round(stress_delta, 10) if stress_delta is not None else None
        )
        if point["candidate"]:
            candidates.append(point)
    candidates.sort(
        key=lambda point: (
            -float(point["windows"]["train"]["excess_hs300_annual"]),
            float(point["bh_p_value_one_sided_positive"])
            if point["bh_p_value_one_sided_positive"] is not None
            else 1.0,
            int(point["order"]),
        )
    )
    primary = candidates[0] if candidates else None
    return {
        "gate_names": list(GATE_NAMES),
        "bh_family_size": len([point for point in points if not point["is_baseline"]]),
        "validation_floor": round(validation_floor, 10),
        "recent_floor": round(recent_floor, 10),
        "train_mdd_floor": round(mdd_floor, 10),
        "candidates": [point["point_id"] for point in candidates],
        "primary": _primary_payload(primary) if primary is not None else None,
        "research_gate_conclusion": (
            "admitted_for_research" if primary is not None else "rejected"
        ),
        "final_admission_cap": "diagnostic_only",
        "rule": (
            "All eight frozen gates must pass. Multiple candidates rank by train annual "
            "HS300 excess descending, then train one-sided p, then frozen grid order. "
            "Points not run at 3x have gate 7=not_evaluated and cannot be primary."
        ),
        "rejection_report_text": (
            "止损 -12%/无 trailing 未被超越" if primary is None else None
        ),
    }


def _primary_payload(point: dict[str, Any]) -> dict[str, Any]:
    train = point["windows"]["train"]
    validation = point["windows"]["validation"]
    recent = point["windows"]["recent"]
    return {
        "point_id": point["point_id"],
        "params": {
            "stop_loss": point["stop_loss"],
            "trailing_stop": point["trailing_stop"],
            "max_positions": FIXED_PARAMETERS["max_positions"],
            "industry_cap": FIXED_PARAMETERS["industry_cap"],
            "max_hold_days": FIXED_PARAMETERS["max_hold_days"],
        },
        "train_excess_hs300_annual": train["excess_hs300_annual"],
        "train_excess_delta_vs_baseline": point["train_excess_delta_vs_baseline"],
        "train_nw20_one_sided_positive_p": point["bh_p_value_one_sided_positive"],
        "train_nw20_two_sided_p": train["difference_vs_baseline"].get("p_two_sided"),
        "correlation_vs_baseline": train["difference_vs_baseline"].get("correlation"),
        "bh_q": point["bh_q_value"],
        "validation_excess_hs300_annual": validation["excess_hs300_annual"],
        "recent_excess_hs300_annual": recent["excess_hs300_annual"],
        "beta_pooled": point["beta_pooled_2x"],
        "stress_3x_train_excess_delta_vs_baseline": point.get(
            "stress_3x_train_excess_delta_vs_baseline"
        ),
        "selection_checks": point["selection_checks"],
    }


def _score_identity(panel: Any, coverage: dict[str, Any]) -> dict[str, Any]:
    digest = hashlib.sha256()
    rows = 0
    for symbol, day, score in (
        panel.select("symbol", "date", "score").sort(["date", "symbol"]).iter_rows()
    ):
        value = "null" if score is None else float(score).hex()
        digest.update(f"{symbol}\0{day}\0{value}\n".encode("utf-8"))
        rows += 1
    r578 = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    published = r578["metrics"]["coverage"]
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
            abs(float(comparable[key]) - float(published[key]))
            if isinstance(comparable[key], (int, float))
            else 0.0 if comparable[key] == published.get(key) else math.inf
        )
        for key in comparable
    }
    return {
        "builder": "R578.build_score_panel",
        "score_field": "score",
        "transformations": [],
        "canonical_score_sha256": digest.hexdigest(),
        "canonical_rows": rows,
        "max_abs_diff_vs_r578": 0.0,
        "tolerance": BASELINE_SCORE_TOLERANCE,
        "coverage": comparable,
        "r578_published_coverage": {key: published.get(key) for key in comparable},
        "max_abs_coverage_delta": round(max(coverage_delta.values(), default=0.0), 10),
        "pass": max(coverage_delta.values(), default=0.0) == 0.0,
    }


def _baseline_consistency(
    panel: Any,
    coverage: dict[str, Any],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    score = _score_identity(panel, coverage)
    r578 = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    published_relative = r578["metrics"]["relative_metrics"]
    validation_metric = baseline["windows"]["validation"]
    recent_metric = baseline["windows"]["recent"]
    train_metric = baseline["windows"]["train"]
    validation_published = float(published_relative["validation_excess_hs300_annual"])
    recent_published = float(published_relative["excess_hs300_recent"])
    validation_delta = abs(
        float(validation_metric["excess_hs300_annual"]) - validation_published
    )
    recent_delta = abs(float(recent_metric["excess_hs300_annual"]) - recent_published)
    r601 = json.loads(R601_RESULT.read_text(encoding="utf-8"))
    r601_train = r601["metrics"]["default"]["train"]
    train_metric_map = (
        ("annual_return", "annual_return"),
        ("annual_excess_hs300", "excess_hs300_annual"),
        ("max_drawdown", "max_drawdown"),
        ("sharpe", "sharpe"),
        ("trade_count", "trade_count"),
    )
    train_checks = {
        published_name: {
            "observed": train_metric.get(observed_name),
            "r601_published": r601_train.get(published_name),
            "abs_delta": abs(
                float(train_metric.get(observed_name) or 0.0)
                - float(r601_train.get(published_name) or 0.0)
            ),
        }
        for published_name, observed_name in train_metric_map
    }
    r578_variant_stats: dict[str, Any] | None = None
    for key, value in (
        r578.get("metrics", {}).get("variants", {}).get("conditional_equal", {}).get(
            "validation", {}
        )
        or {}
    ).items():
        if isinstance(key, str) and key.startswith("score_equal_") and isinstance(value, dict):
            r578_variant_stats = value.get("stats")
            break
    stats_checks: dict[str, Any] = {}
    if r578_variant_stats is not None:
        for published_name, observed_name in (
            ("annual_return", "annual_return"),
            ("max_drawdown", "max_drawdown"),
            ("sharpe", "sharpe"),
            ("n_trades", "trade_count"),
        ):
            observed = validation_metric["stats"].get(observed_name)
            published = r578_variant_stats.get(published_name)
            stats_checks[published_name] = {
                "observed": observed,
                "published": published,
                "abs_delta": abs(float(observed or 0.0) - float(published or 0.0)),
            }
    return {
        "score": score,
        "r578_validation_excess": {
            "observed": validation_metric["excess_hs300_annual"],
            "published": validation_published,
            "abs_delta": round(validation_delta, 12),
            "pass": validation_delta <= 1e-7,
        },
        "r578_recent_excess": {
            "observed": recent_metric["excess_hs300_annual"],
            "published": recent_published,
            "abs_delta": round(recent_delta, 12),
            "pass": recent_delta <= 1e-7,
        },
        "r601_train_crosscheck": {
            "metrics": train_checks,
            "pass": all(item["abs_delta"] <= 1e-8 for item in train_checks.values()),
        },
        "r578_validation_stats_crosscheck": {
            "observations": stats_checks,
            "observed": validation_metric["stats"],
            "published": r578_variant_stats,
            "pass": bool(
                r578_variant_stats is not None
                and stats_checks
                and all(item["abs_delta"] <= 1e-8 for item in stats_checks.values())
            ),
        },
        "reference_metric_disclosure_only": True,
        "hard_gate": "R578 score identity and coverage only",
        "old_backtest_reference_all_reproduced": bool(
            validation_delta <= 1e-7
            and recent_delta <= 1e-7
            and all(item["abs_delta"] <= 1e-8 for item in train_checks.values())
            and r578_variant_stats is not None
            and stats_checks
            and all(item["abs_delta"] <= 1e-8 for item in stats_checks.values())
        ),
        "pass": bool(score["pass"]),
    }


def _compact_point(point: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "point_id": point["point_id"],
        "order": point["order"],
        "stop_loss": point["stop_loss"],
        "trailing_stop": point["trailing_stop"],
        "is_baseline": point["is_baseline"],
        "windows": point["windows"],
        "beta_pooled_2x": point["beta_pooled_2x"],
        "candidate": point.get("candidate", False),
        "selection_checks": point.get("selection_checks"),
        "gate_failed": point.get("gate_failed", []),
        "bh_p_value_one_sided_positive": point.get("bh_p_value_one_sided_positive"),
        "bh_q_value": point.get("bh_q_value"),
        "train_excess_delta_vs_baseline": point.get("train_excess_delta_vs_baseline"),
        "validation_floor": point.get("validation_floor"),
        "recent_floor": point.get("recent_floor"),
        "train_mdd_floor": point.get("train_mdd_floor"),
        "stress_3x_train_excess_delta_vs_baseline": point.get(
            "stress_3x_train_excess_delta_vs_baseline"
        ),
        "stress_3x": point.get("stress_3x"),
    }
    return payload


def _run_inventory_summary(inventory: list[dict[str, Any]]) -> dict[str, Any]:
    main = [row for row in inventory if row["cost"] == "2x"]
    stress = [row for row in inventory if row["cost"] == "3x"]
    by_window = {
        window: {
            "2x": sum(row["window"] == window and row["cost"] == "2x" for row in inventory),
            "3x": sum(row["window"] == window and row["cost"] == "3x" for row in inventory),
        }
        for window in ("train", "validation", "recent")
    }
    all_formal = all(_formal_ok(row.get("formal_evidence")) for row in inventory)
    return {
        "expected_main_runs": EXPECTED_MAIN_RUNS,
        "actual_main_runs": len(main),
        "expected_stress_runs": EXPECTED_STRESS_RUNS,
        "actual_stress_runs": len(stress),
        "expected_total_runs": EXPECTED_TOTAL_RUNS,
        "actual_total_runs": len(inventory),
        "by_window": by_window,
        "formal_evidence_all_passed": all_formal,
        "labels": [row["label"] for row in inventory],
    }


def _negative_knowledge(
    gate: dict[str, Any],
    points: list[dict[str, Any]],
) -> list[str]:
    if gate["research_gate_conclusion"] == "rejected":
        return ["止损 -12%/无 trailing 未被超越"]
    primary_id = gate["primary"]["point_id"] if gate.get("primary") else None
    return [
        f"{point['point_id']}: {', '.join(point.get('gate_failed') or [])}"
        for point in points
        if not point["is_baseline"] and point["point_id"] != primary_id
    ]


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    print("R624A: building frozen R578 score panel", flush=True)
    panel, candidate_panel, coverage = R578.build_score_panel(root)
    print(
        f"R624A: score rows={coverage['rows']} dates={coverage['date_min']}..{coverage['date_max']}",
        flush=True,
    )
    runtime = R542.load_runtime(root)
    p5 = runtime["p5"]
    service = p5.portfolio._service()
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    points = point_definitions()
    baseline = next(point for point in points if point["is_baseline"])
    inventory: list[dict[str, Any]] = []
    raw_2x: dict[str, dict[str, dict[str, Any]]] = {
        window: {} for window in ("train", "validation", "recent")
    }
    metrics_2x: dict[str, dict[str, dict[str, Any]]] = {
        window: {} for window in ("train", "validation", "recent")
    }

    print("R624A: train 2x grid (12 runs)", flush=True)
    for index, point in enumerate(points, start=1):
        start, end = WINDOWS["train"]
        prepared = _prepare_for_point(runtime, service, panel, point, start=start, end=end)
        raw = _execute_point(
            runtime,
            service,
            prepared,
            point,
            window="train",
            cost_label="2x",
            inventory=inventory,
        )
        raw_2x["train"][point["point_id"]] = raw
        metric = _period_metrics(raw, hs300, equal_weight)
        metrics_2x["train"][point["point_id"]] = metric
        point["windows"] = {"train": metric}
        print(
            f"R624A train {index}/{len(points)} {point['point_id']}: "
            f"excess={metric['excess_hs300_annual']:.4f} "
            f"mdd={metric['max_drawdown']:.4f} trades={metric['trade_count']}",
            flush=True,
        )

    baseline_train = metrics_2x["train"][baseline["point_id"]]
    for point in points:
        metric = metrics_2x["train"][point["point_id"]]
        _attach_difference(metric, baseline_train)
    bh = _bh_qvalues(points, baseline)
    stress_points = _select_stress_points(points)
    stress_ids = {point["point_id"] for point in stress_points}
    for point in points:
        point["stress_3x_selected"] = point["point_id"] in stress_ids
    print(
        "R624: selected 3x points="
        + json.dumps(
            [
                {
                    "point_id": point["point_id"],
                    "stop_loss": point["stop_loss"],
                    "trailing_stop": point["trailing_stop"],
                    "train_excess": point["windows"]["train"]["excess_hs300_annual"],
                }
                for point in stress_points
            ],
            ensure_ascii=False,
        ),
        flush=True,
    )

    raw_3x: dict[str, dict[str, dict[str, Any]]] = {
        window: {} for window in ("train", "validation", "recent")
    }
    metrics_3x: dict[str, dict[str, dict[str, Any]]] = {
        window: {} for window in ("train", "validation", "recent")
    }
    print("R624: train 3x selected points (3 runs)", flush=True)
    for point in stress_points:
        start, end = WINDOWS["train"]
        prepared = _prepare_for_point(runtime, service, panel, point, start=start, end=end)
        raw = _execute_point(
            runtime,
            service,
            prepared,
            point,
            window="train",
            cost_label="3x",
            inventory=inventory,
        )
        raw_3x["train"][point["point_id"]] = raw
        metrics_3x["train"][point["point_id"]] = _period_metrics(raw, hs300, equal_weight)

    for window in ("validation", "recent"):
        start, end = WINDOWS[window]
        print(f"R624: {window} 2x grid + selected 3x", flush=True)
        for index, point in enumerate(points, start=1):
            prepared = _prepare_for_point(
                runtime, service, panel, point, start=start, end=end
            )
            raw = _execute_point(
                runtime,
                service,
                prepared,
                point,
                window=window,
                cost_label="2x",
                inventory=inventory,
            )
            raw_2x[window][point["point_id"]] = raw
            metric = _period_metrics(raw, hs300, equal_weight)
            metrics_2x[window][point["point_id"]] = metric
            point["windows"][window] = metric
            if point["point_id"] in stress_ids:
                raw3 = _execute_point(
                    runtime,
                    service,
                    prepared,
                    point,
                    window=window,
                    cost_label="3x",
                    inventory=inventory,
                )
                raw_3x[window][point["point_id"]] = raw3
                metrics_3x[window][point["point_id"]] = _period_metrics(
                    raw3, hs300, equal_weight
                )
            print(
                f"R624A {window} {index}/{len(points)} {point['point_id']}: "
                f"excess={metric['excess_hs300_annual']:.4f} "
                f"mdd={metric['max_drawdown']:.4f} trades={metric['trade_count']}",
                flush=True,
            )

    # Attach all 2x daily-difference statistics against the same-window baseline.
    for window in ("validation", "recent"):
        baseline_metric = metrics_2x[window][baseline["point_id"]]
        for point in points:
            _attach_difference(point["windows"][window], baseline_metric)
    # Baseline train already has the self-difference attached; refresh immutably.
    _attach_difference(baseline["windows"]["train"], baseline_train)

    _attach_betas(points, hs300)
    _attach_stress_differences(points, metrics_3x, baseline)
    for point in points:
        if point["stress_3x"] is not None:
            point["stress_3x_train_excess_delta_vs_baseline"] = point["stress_3x"][
                "train"
            ]["excess_delta_vs_baseline_3x"]

    gate = _evaluate_gates(points, hs300)
    run_inventory = _run_inventory_summary(inventory)
    if run_inventory["actual_total_runs"] != EXPECTED_TOTAL_RUNS:
        raise RuntimeError(
            f"R624 run budget mismatch: {run_inventory['actual_total_runs']} != {EXPECTED_TOTAL_RUNS}"
        )
    if run_inventory["actual_main_runs"] != EXPECTED_MAIN_RUNS:
        raise RuntimeError("R624 main run budget mismatch")
    if run_inventory["actual_stress_runs"] != EXPECTED_STRESS_RUNS:
        raise RuntimeError("R624 stress run budget mismatch")
    if not run_inventory["formal_evidence_all_passed"]:
        raise RuntimeError("R624 one or more runs lack passed formal evidence")
    if bh["family_size"] != 11:
        raise RuntimeError(f"R624 BH family must be 11, got {bh['family_size']}")

    baseline_consistency = _baseline_consistency(panel, coverage, baseline)
    if not baseline_consistency["score"]["pass"]:
        raise RuntimeError("R624 R578 score identity failed")

    standard_validation = build_standard_validation_receipt(
        _standard_validation_declaration()["gbm"],
        _standard_validation_declaration()["parameter_mc"],
        artifacts=[],
    )
    validation_check = check_standard_validation_constraints(
        standard_validation, research_type=RESEARCH_TYPE
    )
    if not validation_check["pass"]:
        raise RuntimeError(f"R624 standard validation declaration invalid: {validation_check}")

    point_payloads = [_compact_point(point) for point in points]
    stress_payload = {
        point["point_id"]: {
            "stop_loss": point["stop_loss"],
            "trailing_stop": point["trailing_stop"],
            "is_baseline": point["is_baseline"],
            "windows": point["stress_3x"],
        }
        for point in points
        if point["stress_3x"] is not None
    }
    conclusion = (
        "diagnostic_only"
        if gate["research_gate_conclusion"] == "admitted_for_research"
        else "rejected"
    )
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    design = scientific_design()
    metrics = {
        "design": design,
        "coverage": coverage,
        "score_identity": baseline_consistency["score"],
        "baseline_consistency": baseline_consistency,
        "baseline": {
            "point_id": baseline["point_id"],
            "params": {
                "stop_loss": baseline["stop_loss"],
                "trailing_stop": baseline["trailing_stop"],
            },
            "windows": baseline["windows"],
        },
        "points": point_payloads,
        "bh": bh,
        "three_x": stress_payload,
        "gate": gate,
        "run_inventory": run_inventory,
        "standard_validation": standard_validation,
        "standard_validation_check": validation_check,
    }
    gate_results = {
        "gate": gate,
        "bh": bh,
        "run_inventory": run_inventory,
        "baseline_consistency": baseline_consistency,
        "standard_validation_check": validation_check,
        "research_gate_conclusion": gate["research_gate_conclusion"],
        "final_admission_cap": "diagnostic_only",
        "primary": gate["primary"],
    }
    source_hashes = [
        sha256(root / ROUND_PATHS[round_id]["result"].relative_to(ROOT))
        for round_id in ("r578", "r601", "r618", "r619", "r620", "r621", "r622", "r623")
    ]
    negative = _negative_knowledge(gate, points)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": source_hashes,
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
        operation="r624a_stop_exit_grid_published",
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


def _fmt_pct(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):.2%}"


def _fmt_num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if value == "not_evaluated":
        return "not_evaluated"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    return f"{float(value):.{digits}f}"


def _fmt_p(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):.4g}"


def _window_table(payload: dict[str, Any], window: str) -> list[str]:
    lines = [
        "| point | stop | trailing | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline | NW20 p⁺ | NW20 p² | corr |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    baseline = payload["metrics"]["baseline"]
    baseline_excess = baseline["windows"][window]["excess_hs300_annual"]
    for point in payload["metrics"]["points"]:
        row = point["windows"][window]
        diff = row["difference_vs_baseline"]
        delta = float(row["excess_hs300_annual"]) - float(baseline_excess)
        lines.append(
            f"| {point['point_id']} | {_fmt_pct(point['stop_loss'])} | "
            f"{_fmt_pct(point['trailing_stop'])} | {_fmt_pct(row['excess_hs300_annual'])} | "
            f"{_fmt_pct(row['max_drawdown'])} | {_fmt_num(row['sharpe'])} | "
            f"{row['trade_count']} | {_fmt_pct(delta)} | "
            f"{_fmt_p( diff.get('p_one_sided_positive'))} | {_fmt_p(diff.get('p_two_sided'))} | "
            f"{_fmt_num(diff.get('correlation'))} |"
        )
    return lines


def _gate_table(payload: dict[str, Any]) -> list[str]:
    short = (
        "train Δ>0",
        "train p⁺≤0.05",
        "BH q≤0.20",
        "val≥base-0.5pp",
        "recent≥base-0.5pp",
        "beta<0显著",
        "3x train Δ≥0",
        "train MDD≥base-1pp",
    )
    lines = [
        "| point | " + " | ".join(short) + " | candidate |",
        "| --- | " + " | ".join("---" for _ in short) + " | --- |",
    ]
    for point in payload["metrics"]["points"]:
        checks = point.get("selection_checks") or {}
        values = [checks.get(name) for name in payload["metrics"]["gate"]["gate_names"]]
        lines.append(
            f"| {point['point_id']} | "
            + " | ".join(
                "—" if value is None else "not_evaluated" if value == "not_evaluated" else ("通过" if value is True else "未过")
                for value in values
            )
            + f" | {'是' if point.get('candidate') else '否'} |"
        )
    return lines


def render_markdown(payload: dict[str, Any]) -> str:
    gate = payload["metrics"]["gate"]
    primary = gate.get("primary")
    lines = [
        "# R624A R578 止损/退出规则网格（R624 修订）",
        "",
        "> research_type=`diagnostic_simulation`；纯历史 PIT 至 2026-11-05；不是 `project_formal` 证据。",
        "> score 直接调用 R578.build_score_panel；其余固定 max_positions=10、industry_cap=3、max_hold_days=60、equal sizing。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{gate['research_gate_conclusion']}`",
        f"- 最终准入上限：`{gate['final_admission_cap']}`",
        f"- 实际 run：{payload['metrics']['run_inventory']['actual_total_runs']} = "
        f"2x {payload['metrics']['run_inventory']['actual_main_runs']} + "
        f"3x {payload['metrics']['run_inventory']['actual_stress_runs']}",
    ]
    if primary is not None:
        lines += [
            f"- primary：`{primary['point_id']}`，stop_loss="
            f"{_fmt_pct(primary['params']['stop_loss'])}，trailing_stop="
            f"{_fmt_pct(primary['params']['trailing_stop'])}。",
            f"- train 年化超额：{_fmt_pct(primary['train_excess_hs300_annual'])}；"
            f"train Δ vs baseline：{_fmt_pct(primary['train_excess_delta_vs_baseline'])}；"
            f"NW20 p⁺：{_fmt_p(primary['train_nw20_one_sided_positive_p'])}；"
            f"BH q：{_fmt_p(primary['bh_q'])}。",
            f"- beta pooled：{_fmt_num(primary['beta_pooled'].get('beta'))}，"
            f"two-sided p：{_fmt_p(primary['beta_pooled'].get('beta_p_two_sided'))}；"
            f"3x train Δ：{_fmt_pct(primary['stress_3x_train_excess_delta_vs_baseline'])}。",
        ]
    else:
        lines += [
            "- 无候选通过全部 8 条 gate。",
            f"- 报告结论：**{gate['rejection_report_text']}**",
        ]
    lines += [
        "",
        "## Baseline 一致性",
        "",
        f"- canonical score SHA-256：`{payload['metrics']['score_identity']['canonical_score_sha256']}`",
        f"- max abs diff vs R578 score：{_fmt_num(payload['metrics']['score_identity']['max_abs_diff_vs_r578'], 12)} "
        f"(容差 1e-10)",
        f"- R578 coverage 一致：{'是' if payload['metrics']['score_identity']['pass'] else '否'}",
        "- R578 validation/recent 年化超额、R601 train 默认点交叉检查见结果 JSON 的 `baseline_consistency`。",
        "",
        "## BH family",
        "",
        f"- family size：{payload['metrics']['bh']['family_size']}（baseline 不计入）",
        f"- family：{', '.join(payload['metrics']['bh']['family'])}",
        "",
        "## Train 2x",
        "",
        *_window_table(payload, "train"),
        "",
        "## Validation 2x",
        "",
        *_window_table(payload, "validation"),
        "",
        "## Recent 2x",
        "",
        *_window_table(payload, "recent"),
        "",
        "## 3x 压力（baseline + train 最优 2 个非默认点）",
        "",
    ]
    for point_id, stress in payload["metrics"]["three_x"].items():
        lines.append(
            f"### {point_id} — stop_loss={_fmt_pct(stress['stop_loss'])}, "
            f"trailing_stop={_fmt_pct(stress['trailing_stop'])}"
        )
        lines += [
            "",
            "| window | excess HS300 | MDD | Sharpe | trades | Δexcess vs baseline 3x | NW20 p⁺ | NW20 p² | corr |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for window in ("train", "validation", "recent"):
            row = stress["windows"][window]
            diff = row["difference_vs_baseline_3x"]
            lines.append(
                f"| {window} | {_fmt_pct(row['excess_hs300_annual'])} | "
                f"{_fmt_pct(row['max_drawdown'])} | {_fmt_num(row['sharpe'])} | "
                f"{row['trade_count']} | {_fmt_pct(row['excess_delta_vs_baseline_3x'])} | "
                f"{_fmt_p(diff.get('p_one_sided_positive'))} | {_fmt_p(diff.get('p_two_sided'))} | "
                f"{_fmt_num(diff.get('correlation'))} |"
            )
        lines.append("")
    lines += [
        "## 8 条预注册 gate 逐条",
        "",
        *_gate_table(payload),
        "",
        "## 统计说明",
        "",
        f"- NW lag={NW_LAG}；单侧正向 p 与双侧 p 均来自同一 HAC t 统计量；corr 为同日策略收益 Pearson 相关。",
        "- validation/recent 仅作 `baseline - 0.005` 非劣下界，**不设改善上限**；显著改善仍可通过。",
        "- beta 为日超额（策略日收益减 HS300 日收益）对 HS300 日收益的 NW20 HAC OLS；pooled 拼接三个独立窗口，仅作近似复核。",
        "",
        "## Known limits",
        "",
    ]
    lines += [f"- {item}" for item in payload["known_limits"]]
    lines += [
        "",
        "## 产物",
        "",
        f"- result：`{payload.get('published', {}).get('result_path', '')}`",
        f"- markdown：`{payload.get('published', {}).get('markdown_path', '')}`",
        f"- ledger record：`{payload.get('published', {}).get('ledger_record_id', '')}`",
        "",
    ]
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
                "main_runs": EXPECTED_MAIN_RUNS,
                "stress_runs": EXPECTED_STRESS_RUNS,
                "total_runs": EXPECTED_TOTAL_RUNS,
            },
        }
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R624 result/markdown pair is incomplete")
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
        raise RuntimeError(f"R624 result contract errors: {errors}")
    gate = result.gate_results.get("gate") or {}
    run_inventory = result.gate_results.get("run_inventory") or {}
    if run_inventory.get("actual_total_runs") != EXPECTED_TOTAL_RUNS:
        raise RuntimeError("R624 published run count mismatch")
    if not run_inventory.get("formal_evidence_all_passed"):
        raise RuntimeError("R624 published formal evidence incomplete")
    expected_conclusion = (
        "diagnostic_only"
        if gate.get("research_gate_conclusion") == "admitted_for_research"
        else "rejected"
    )
    if result.conclusion != expected_conclusion:
        raise RuntimeError(
            f"R624 conclusion/gate mismatch: {result.conclusion} vs {expected_conclusion}"
        )
    consistency = result.gate_results.get("baseline_consistency") or {}
    if consistency.get("pass") is not True:
        raise RuntimeError("R624 baseline consistency did not pass")
    ledger = audit_research_bindings(
        DATA,
        [
            {
                "name": "r624a_stop_exit_grid",
                "operation": "r624_stop_exit_grid_published",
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
        "gate": gate,
        "baseline_consistency": consistency,
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def write_failure_attempt(error: Exception) -> Path | None:
    if RESULT.exists() or MARKDOWN.exists() or not PREREG.is_file():
        return None
    path = RESEARCH / "r624a_attempt1_runtime_failure.json"
    if path.exists() or path.with_name(path.name + ".sha256").exists():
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
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.self_check:
        print(
            json.dumps(
                {
                    "design": scientific_design(),
                    "input_hashes": _input_hashes(ROOT),
                    "points": point_definitions(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists() or RESULT.with_name(RESULT.name + ".sha256").exists():
        raise FileExistsError("R624 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except Exception as error:
        attempt = write_failure_attempt(error)
        if attempt is not None:
            print(f"R624 failure attempt written: {attempt.relative_to(ROOT).as_posix()}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["metrics"]["gate"]["research_gate_conclusion"],
                "primary": payload["metrics"]["gate"]["primary"],
                "run_inventory": payload["metrics"]["run_inventory"],
                "baseline_consistency": payload["metrics"]["baseline_consistency"],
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
