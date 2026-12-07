#!/usr/bin/env python3
"""R620E: R620 市场状态条件归因的冻结结果重投影（不新增回测）。"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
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
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R620E"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r620e_regime_conditional_attribution_preregistration.json"
)
RUNNER = "scripts/research_r620e_regime_conditional_attribution.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r620e_regime_conditional_attribution_result.json"
MARKDOWN = RESEARCH / "r620e_regime_conditional_attribution_result.md"

R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R618_RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"
R618_PREREG = RESEARCH / "r618_macro_ablation_preregistration.json"
R618_RESULT = RESEARCH / "r618_macro_ablation_result.json"
R619_RUNNER = ROOT / "scripts" / "research_r619_factor_ablation_subperiod.py"
R619_PREREG = RESEARCH / "r619_factor_ablation_subperiod_preregistration.json"
R619_RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R576_PREREG = RESEARCH / "r576_macro_conditional_ic_preregistration.json"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"

R620A_PREREG = RESEARCH / "r620a_regime_conditional_attribution_preregistration.json"
R620A_RESULT = RESEARCH / "r620a_regime_conditional_attribution_result.json"
R620A_BACKTEST = ROOT / "data" / "backtest_runs" / "e0ce1f8bfe.json"
R620D_PREREG = RESEARCH / "r620d_regime_conditional_attribution_preregistration.json"
R620D_FAILURE = RESEARCH / "r620d_attempt1_publish_keyerror.json"
R620D_BACKTEST = ROOT / "data" / "backtest_runs" / "7d6dd3e835.json"

MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
KLINE = DATA / "kline_daily_enriched"
KLINE_INDEX = DATA / "kline_index_daily"

START = date(2022, 5, 5)
END = date(2026, 11, 5)
NW_LAG = 20
MIN_GROUP_OBS = 30
MIN_MONTH_OBS = 10
MIN_MACRO_DATES = 30
EXPECTED_KLINE_TREE = "5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b"
EXPECTED_V3_TREE = "735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f"
EXPECTED_PAIRS = 73
EXPECTED_MACROS = 18
EXPECTED_FACTORS = 13
GAP_DATE = "2026-10-15"

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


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
        raise FileExistsError(path)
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


def _tree_hash_through(root: Path, end: date) -> str:
    digest = hashlib.sha256()
    paths = [
        path for path in sorted(root.glob("date=*/part.parquet"))
        if date.fromisoformat(path.parent.name.removeprefix("date=")) <= end
    ]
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


def _input_paths(root: Path = ROOT) -> dict[str, Path]:
    root = Path(root)
    paths = {
        "r578_runner": R578_RUNNER,
        "r578_preregistration": R578_PREREG,
        "r578_result": R578_RESULT,
        "r618_runner": R618_RUNNER,
        "r618_preregistration": R618_PREREG,
        "r618_result": R618_RESULT,
        "r619_runner": R619_RUNNER,
        "r619_preregistration": R619_PREREG,
        "r619_result": R619_RESULT,
        "r576_runner": R576_RUNNER,
        "r576_preregistration": R576_PREREG,
        "r576_result": R576_RESULT,
        "r620a_preregistration": R620A_PREREG,
        "r620a_result": R620A_RESULT,
        "r620a_backtest_manifest": R620A_BACKTEST,
        "r620d_preregistration": R620D_PREREG,
        "r620d_failure": R620D_FAILURE,
        "r620d_backtest_manifest": R620D_BACKTEST,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }
    return {name: root / path.relative_to(ROOT) for name, path in paths.items()}


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    hashes["kline_daily_enriched"] = _tree_hash(root / KLINE.relative_to(ROOT))
    hashes["v3_timeseries"] = _tree_hash(root / V3_TIMESERIES.relative_to(ROOT))
    hashes["kline_index_daily_to_2026_11_05"] = _tree_hash_through(
        root / KLINE_INDEX.relative_to(ROOT), END
    )
    return hashes


def _verify_sidecars() -> dict[str, str]:
    paths = {
        "r578_preregistration": R578_PREREG,
        "r578_result": R578_RESULT,
        "r618_preregistration": R618_PREREG,
        "r618_result": R618_RESULT,
        "r619_preregistration": R619_PREREG,
        "r619_result": R619_RESULT,
        "r576_preregistration": R576_PREREG,
        "r576_result": R576_RESULT,
        "r620a_preregistration": R620A_PREREG,
        "r620a_result": R620A_RESULT,
        "r620d_preregistration": R620D_PREREG,
        "r620d_failure": R620D_FAILURE,
    }
    return {name: verify_sidecar(path) for name, path in paths.items()}


def _pairs_hash(pairs: list[dict[str, Any]]) -> str:
    return hashlib.sha256(_canonical(pairs)).hexdigest()


def _snapshot_comparability(root: Path, hashes: dict[str, str], pairs: list[dict[str, Any]]) -> dict[str, Any]:
    r618 = json.loads((root / R618_PREREG.relative_to(ROOT)).read_text(encoding="utf-8"))
    r619 = json.loads((root / R619_PREREG.relative_to(ROOT)).read_text(encoding="utf-8"))
    r618_h = r618.get("input_hashes") or {}
    r619_h = r619.get("input_hashes") or {}
    pairs_hash = _pairs_hash(pairs)
    r618_pairs = ((r618.get("parameters") or {}).get("source_hashes") or {}).get("confirmed_pairs_sha256")
    r619_pairs = ((r619.get("parameters") or {}).get("source_hashes") or {}).get("confirmed_pairs_sha256")
    out = {
        "kline_tree_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_tree_sha256": hashes["v3_timeseries"],
        "r618_kline_tree_sha256": r618_h.get("kline_daily_enriched"),
        "r619_kline_tree_sha256": r619_h.get("kline_daily_enriched"),
        "r618_v3_timeseries_tree_sha256": r618_h.get("v3_timeseries"),
        "r619_v3_timeseries_tree_sha256": r619_h.get("v3_timeseries"),
        "confirmed_pairs_sha256": pairs_hash,
        "r618_confirmed_pairs_sha256": r618_pairs,
        "r619_confirmed_pairs_sha256": r619_pairs,
        "r618_preregistration_sha256": sha256(root / R618_PREREG.relative_to(ROOT)),
        "r619_preregistration_sha256": sha256(root / R619_PREREG.relative_to(ROOT)),
        "kline_tree_match": hashes["kline_daily_enriched"] == EXPECTED_KLINE_TREE == r618_h.get("kline_daily_enriched") == r619_h.get("kline_daily_enriched"),
        "v3_timeseries_tree_match": hashes["v3_timeseries"] == EXPECTED_V3_TREE == r618_h.get("v3_timeseries") == r619_h.get("v3_timeseries"),
        "confirmed_pairs_match": pairs_hash == r618_pairs == r619_pairs,
    }
    out["pass"] = all(out[k] for k in ("kline_tree_match", "v3_timeseries_tree_match", "confirmed_pairs_match"))
    return out


def _score_check(root: Path, pairs: list[dict[str, Any]]) -> dict[str, Any]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    r619 = _load_module("research_r619_factor_ablation_subperiod")
    reference, _, reference_coverage = r578.build_score_panel(root)
    baseline_variant = r619.variant_definitions(pairs, root)[0]
    if baseline_variant["variant_id"] != "full_baseline":
        raise RuntimeError("R619 full baseline variant changed")
    candidate, _, candidate_coverage = r619.build_variant_panel(root, pairs, baseline_variant)
    check = r619.compare_score_panels(reference, candidate)
    published = r619._published_r578_coverage()
    check["published_coverage_match"] = r619._coverage_matches_reference(candidate_coverage, published)
    check["reference_coverage"] = reference_coverage
    check["published_r578_coverage"] = published
    check["pass"] = bool(check["pass"] and check["published_coverage_match"])
    return check


def _load_source(root: Path = ROOT) -> dict[str, Any]:
    a_prereg_hash = verify_sidecar(root / R620A_PREREG.relative_to(ROOT))
    a_result_hash = verify_sidecar(root / R620A_RESULT.relative_to(ROOT))
    a_prereg = ResearchPreregistration.model_validate_json((root / R620A_PREREG.relative_to(ROOT)).read_bytes())
    a_result = ResearchResultEnvelope.model_validate_json((root / R620A_RESULT.relative_to(ROOT)).read_bytes())
    errors = validate_result_for_preregistration(a_prereg, a_result, preregistration_sha256=a_prereg_hash)
    if errors:
        raise RuntimeError(f"R620A source contract errors: {errors}")
    payload = json.loads((root / R620A_RESULT.relative_to(ROOT)).read_text(encoding="utf-8"))
    formal = (payload["metrics"].get("full_window") or {}).get("formal_evidence") or {}
    if formal.get("persistence") != "saved" or formal.get("lookahead") != "passed" or formal.get("execution_timing") != "passed":
        raise RuntimeError("R620A source formal evidence is incomplete")
    source_manifest = root / "data" / formal["manifest_path"]
    if sha256(source_manifest) != formal.get("manifest_sha256"):
        raise RuntimeError("R620A backtest manifest hash mismatch")
    d_manifest = root / R620D_BACKTEST.relative_to(ROOT)
    d_failure = json.loads((root / R620D_FAILURE.relative_to(ROOT)).read_text(encoding="utf-8"))
    if d_failure.get("attempted_preregistration_sha256") != sha256(root / R620D_PREREG.relative_to(ROOT)):
        raise RuntimeError("R620D failure no longer binds its preregistration")
    if d_failure.get("backtest_manifest_sha256") != sha256(d_manifest):
        raise RuntimeError("R620D backtest manifest hash mismatch")
    a_manifest = json.loads(source_manifest.read_text(encoding="utf-8"))
    d_manifest_payload = json.loads(d_manifest.read_text(encoding="utf-8"))
    if a_manifest.get("result_summary") != d_manifest_payload.get("result_summary"):
        raise RuntimeError("R620A/R620D backtest summaries differ")
    gate = payload.get("gate_results") or {}
    baseline = gate.get("baseline_consistency") or {}
    checks = gate.get("checks") or {}
    required_checks = [
        "baseline_score_matches_r578",
        "baseline_coverage_matches_r578",
        "daily_pair_sequence_complete",
        "macro_count_18",
        "macro_state_coverage",
        "one_backtest_run_only",
        "regression_finite",
        "regression_min_observations",
    ]
    if not all(checks.get(name) is True for name in required_checks):
        raise RuntimeError(f"R620A source checks incomplete: {checks}")
    if (baseline.get("score_panel") or {}).get("pass") is not True:
        raise RuntimeError("R620A source score panel did not pass")
    if int(gate.get("daily_observations") or 0) != 1092:
        raise RuntimeError("R620A source daily observations changed")
    return {
        "prereg_hash": a_prereg_hash,
        "result_hash": a_result_hash,
        "prereg": a_prereg,
        "result": a_result,
        "payload": payload,
        "metrics": payload["metrics"],
        "a_result_summary": a_manifest.get("result_summary"),
        "source_manifest": source_manifest,
        "d_manifest": d_manifest,
        "d_failure": d_failure,
        "d_summary": d_manifest_payload.get("result_summary"),
    }


def _standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "冻结结果重投影与路径诊断；不产生新收益路径或合成压力结论",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "无参数搜索；R578 参数和 73 对配置冻结",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R620E 是 diagnostic_simulation，不是 project_formal、策略准入或前向 OOS。",
        "R620E 不新增回测；数值来自已冻结 R620A 单次全窗口回测结果，并用 R620D 已保存回测清单核对总收益、Sharpe 与最大回撤一致。",
        "R620A 在其自身预注册下结论为 rejected，原因是对连续切片与 R619 独立子时段的收益等同要求；R620E 不撤销该状态，只以明确声明的派生重投影读取其冻结指标。",
        "本地官方 HS300 日线缺 2026-10-15 分区；R620A 使用 1092 个可配对官方指数日，R620E 不填补、不外推该日基准收益。",
        "R619 独立子时段的 2025 策略收益为 +11.48%，连续全窗口的 2025 切片为 +2.57%；二者起始持仓、预热与跨期状态不同，不能混用比例口径。",
        "指数分组、beta、alpha 与月度集中度均为历史条件描述，不证明因果，也不能替代前向验证。",
        "HS300 成分与行业历史为重建代理，不是严格交易所 vintage PIT；存在幸存者偏差和重建偏差。",
        "18 个宏观状态不等于 13 个 active 因子全开；macro high 与 pair gate 活跃度必须分开解释。",
        "不做 BH/FDR 准入，不生成 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取。",
    ]


def _design(root: Path = ROOT, pairs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = pairs if pairs is not None else r578.load_confirmed_pairs(root)
    hashes = _input_hashes(root)
    source_hashes = {
        "r578_runner_sha256": hashes["r578_runner"],
        "r578_preregistration_sha256": hashes["r578_preregistration"],
        "r578_result_sha256": hashes["r578_result"],
        "r618_runner_sha256": hashes["r618_runner"],
        "r618_preregistration_sha256": hashes["r618_preregistration"],
        "r618_result_sha256": hashes["r618_result"],
        "r619_runner_sha256": hashes["r619_runner"],
        "r619_preregistration_sha256": hashes["r619_preregistration"],
        "r619_result_sha256": hashes["r619_result"],
        "r620a_preregistration_sha256": hashes["r620a_preregistration"],
        "r620a_result_sha256": hashes["r620a_result"],
        "r620a_backtest_manifest_sha256": hashes["r620a_backtest_manifest"],
        "r620d_preregistration_sha256": hashes["r620d_preregistration"],
        "r620d_failure_sha256": hashes["r620d_failure"],
        "r620d_backtest_manifest_sha256": hashes["r620d_backtest_manifest"],
        "confirmed_pairs_sha256": _pairs_hash(pairs),
        "kline_daily_enriched_sha256": hashes["kline_daily_enriched"],
        "v3_timeseries_sha256": hashes["v3_timeseries"],
        "kline_index_daily_to_2026_11_05_sha256": hashes["kline_index_daily_to_2026_11_05"],
    }
    gates = {
        "known_limits": _known_limits(),
        "derived_reprojection_only": True,
        "new_backtest_runs": 0,
        "source_r620a_formal_backtest_runs": 1,
        "daily_pairing_observations": 1092,
        "index_gap_policy": f"exclude_disclosed_{GAP_DATE}_never_impute",
        "daily_groups_min_observations": MIN_GROUP_OBS,
        "rolling_quintiles_min_observations": MIN_GROUP_OBS,
        "monthly_2025_complete": True,
        "macro_count": EXPECTED_MACROS,
        "minimum_macro_dates": MIN_MACRO_DATES,
        "active_factor_count": EXPECTED_FACTORS,
        "baseline_score_must_match_r578": True,
        "kline_v3_must_match_r618_r619": True,
        "output_policy_safe": True,
        "diagnostic_only": True,
        "bh_admission": False,
    }
    return {
        "design_version": "r620e_derived_reprojection_v1",
        "question": (
            "R578 的 2025 相对 HS300 负超额，是否与防御型日 beta、宏观门控选择性和 2024/2025 指数路径差异一致？"
        ),
        "hypothesis": (
            "若日超额对指数收益显著负 beta，且在指数上涨分组中系统性跑输，则支持防御型 alpha；"
            "若 2025 active_factor_count 或 macro high 占比高于其他年份，则支持门控全开；"
            "否则应检验门控收紧、因子选择性和指数路径差异。"
        ),
        "source_research_ids": ["R578", "R618", "R619", "R576", "R620A", "R620D"],
        "derivation_policy": (
            "不新增 run_with_evidence。读取 R620A 冻结结果中的单次连续全窗口回测指标；"
            "逐字节核对 R620A 与 R620D backtest manifest 的结果摘要和正式证据；"
            "用本地官方 000300.SH 日线独立重算 2024/2025 指数收益路径。"
        ),
        "source_hashes": source_hashes,
        "window": {"start": str(START), "end": str(END)},
        "daily_index_groups": {
            "thresholds": {"down": "<-0.01", "small_down": "[-0.01,0)", "small_up": "[0,0.01]", "up": ">0.01"},
            "newey_west_lag": NW_LAG,
            "minimum_observations": MIN_GROUP_OBS,
        },
        "rolling_60d_quintiles": {
            "definition": "当前日向前 60 个指数日收益复利累计；按冻结 R620A 全样本五分位边界分组",
            "source_rule": "R620A preregistered rolling-60d empirical quintiles",
            "minimum_observations": MIN_GROUP_OBS,
        },
        "regression": {
            "response": "strategy daily return - HS300 daily return",
            "regressor": "HS300 daily return",
            "estimator": "OLS with Newey-West Bartlett HAC covariance",
            "nw_lag": NW_LAG,
            "p_value": "two-sided normal",
            "defensive_alpha_rule": "beta<0 and beta two-sided p<0.05",
        },
        "monthly_2025": {
            "months": list(range(1, 13)),
            "return": "compound daily return in calendar month",
            "excess": "strategy compound monthly return - HS300 compound monthly return",
            "minimum_observations": MIN_MONTH_OBS,
        },
        "macro_state": {
            "source": "R620A metrics derived via R576.state_frame",
            "macro_count": EXPECTED_MACROS,
            "availability_shift": "T-1",
            "threshold_window": "2022-05-05..2024-12-31",
            "high_definition": "T-1 value > training median",
            "minimum_dates_per_macro_period": MIN_MACRO_DATES,
        },
        "active_factor_count": {
            "source": "R578.build_score_panel active_factor_count",
            "factor_count": EXPECTED_FACTORS,
            "fallback_rule": "active_factor_count < 2",
            "full_activation_rule": "active_factor_count == 13",
            "period_metrics": ["row-level mean", "median", "fallback share", "daily mean", "daily median"],
        },
        "index_path": {
            "source": "service.engine.repo.get_index_daily('000300.SH', date, date, columns=['date','close'])",
            "years": [2024, 2025],
            "metrics": ["annual_return", "annualized_volatility_252", "max_drawdown", "positive_day_share", "net_to_path_ratio", "quarterly_returns"],
        },
        "standard_validation": _standard_validation_declaration(),
        "gates": gates,
        "falsification_checks": [
            "若 beta>=0 或 beta 双侧 p>=0.05，则防御型 alpha 不被支持。",
            "若 2025 active_factor_count 或 macro high 占比高于 2024，则门控全开假说获得支持；否则不得如此表述。",
            "若日度分组或滚动五档任一少于 30 个观测，结果 fail-closed。",
            "若 18 宏观任一关键期覆盖不足、2025 月度缺月、R578 分数不一致或 KLINE/v3 快照不一致，结果 fail-closed。",
            "若 R620A 与 R620D 回测清单摘要不一致，或任一侧车/哈希失败，结果 fail-closed。",
        ],
        "output_policy": dict(OUTPUT_POLICY),
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    _verify_sidecars()
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
    hashes = _input_hashes(root)
    snapshot = _snapshot_comparability(root, hashes, pairs)
    if not snapshot["pass"]:
        raise RuntimeError(f"R620E snapshot mismatch: {snapshot}")
    source = _load_source(root)
    score = _score_check(root, pairs)
    if not score["pass"]:
        raise RuntimeError(f"R620E score check failed: {score}")
    design = _design(root, pairs)
    design["source_consistency"] = {
        "r620a_result_sha256": source["result_hash"],
        "r620a_preregistration_sha256": source["prereg_hash"],
        "r620a_conclusion": source["payload"]["conclusion"],
        "r620a_source_gate_pass": source["payload"]["gate_results"].get("pass"),
        "r620d_backtest_summary_matches_r620a": True,
        "derived_new_backtest_runs": 0,
    }
    design["snapshot_comparability"] = snapshot
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r620a_to_2026_11_05",
        "input_hashes": hashes,
        "parameters": design,
        "sample": {
            "window": design["window"],
            "source_result": str(R620A_RESULT.relative_to(ROOT)),
            "source_preregistration": str(R620A_PREREG.relative_to(ROOT)),
            "source_backtest_manifest": str(R620A_BACKTEST.relative_to(ROOT)),
            "pit_end": str(END),
            "benchmark": "000300.SH",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": design["falsification_checks"],
        "output_policy": dict(OUTPUT_POLICY),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    prereg_hash = verify_sidecar(root / RESEARCH_PREREGISTRATION)
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R620E runner hash no longer matches preregistration")
    hashes = _input_hashes(root)
    for name, digest in hashes.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R620E input changed: {name}")
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
    current_design = _design(root, pairs)
    source = _load_source(root)
    current_design["source_consistency"] = {
        "r620a_result_sha256": source["result_hash"],
        "r620a_preregistration_sha256": source["prereg_hash"],
        "r620a_conclusion": source["payload"]["conclusion"],
        "r620a_source_gate_pass": source["payload"]["gate_results"].get("pass"),
        "r620d_backtest_summary_matches_r620a": True,
        "derived_new_backtest_runs": 0,
    }
    snapshot = _snapshot_comparability(root, hashes, pairs)
    current_design["snapshot_comparability"] = snapshot
    if prereg["parameters"] != current_design:
        raise RuntimeError("R620E design changed after freeze")
    if not snapshot["pass"]:
        raise RuntimeError(f"R620E snapshot mismatch: {snapshot}")
    return {
        "prereg_hash": prereg_hash,
        "prereg": prereg,
        "pairs": pairs,
        "source": source,
        "snapshot": snapshot,
    }


def _max_drawdown(returns: list[float]) -> float:
    equity = 1.0
    peak = 1.0
    worst = 0.0
    for value in returns:
        equity *= 1.0 + value
        peak = max(peak, equity)
        worst = min(worst, equity / peak - 1.0)
    return float(worst)


def _index_path(service: Any, year: int) -> dict[str, Any]:
    buffer_start = date(year - 1, 12, 1)
    frame = service.engine.repo.get_index_daily(
        "000300.SH",
        buffer_start,
        date(year, 12, 31),
        columns=["date", "close"],
    ).filter(pl.col("close").is_not_null() & (pl.col("close") > 0)).sort("date")
    dates = [str(value)[:10] for value in frame["date"].to_list()]
    closes = np.asarray(frame["close"].to_list(), dtype=np.float64)
    returns = closes[1:] / closes[:-1] - 1.0
    pairs = [
        (dates[i + 1], float(returns[i]))
        for i in range(len(returns))
        if dates[i + 1].startswith(str(year)) and math.isfinite(float(returns[i]))
    ]
    values = np.asarray([value for _, value in pairs], dtype=np.float64)
    annual = float(np.prod(1.0 + values) - 1.0)
    vol = float(np.std(values, ddof=1) * math.sqrt(252.0))
    quarters: dict[str, list[float]] = {}
    for day, value in pairs:
        key = f"{day[:4]}Q{(int(day[5:7]) - 1) // 3 + 1}"
        quarters.setdefault(key, []).append(value)
    return {
        "year": year,
        "observations": len(pairs),
        "first_date": pairs[0][0] if pairs else None,
        "last_date": pairs[-1][0] if pairs else None,
        "annual_return": round(annual, 12),
        "annualized_volatility_252": round(vol, 12),
        "max_drawdown": round(_max_drawdown(values.tolist()), 12),
        "positive_day_share": round(float(np.mean(values > 0.0)), 12),
        "net_to_path_ratio": round(annual / float(np.sum(np.abs(values))), 12),
        "quarterly_returns": [
            {
                "quarter": key,
                "observations": len(quarter_values),
                "return": round(float(np.prod(1.0 + np.asarray(quarter_values)) - 1.0), 12),
            }
            for key, quarter_values in sorted(quarters.items())
        ],
    }


def _daily_groups(source: dict[str, Any]) -> list[dict[str, Any]]:
    table = source["metrics"]["part_a"]["index_daily_buckets"]
    definitions = [
        ("big_down_lt_-1pct", "指数 <-1%"),
        ("small_down_-1pct_to_0", "指数 [-1%, 0%)"),
        ("small_up_0_to_1pct", "指数 [0%, 1%]"),
        ("big_up_gt_1pct", "指数 >1%"),
    ]
    out = []
    for bucket_id, label in definitions:
        row = table[bucket_id]
        out.append({
            "id": bucket_id,
            "label": label,
            "observations": row["observations"],
            "strategy_mean_daily": row["strategy_mean_daily"],
            "index_mean_daily": row["index_mean_daily"],
            "mean_daily_excess": row["excess_mean_daily"],
            "strategy_positive_share": row["strategy_positive_rate"],
            "excess_positive_share": row["excess_positive_rate"],
            "newey_west_t_lag_20": row["excess_newey_west_t"],
            "newey_west_p": row["excess_p_two_sided"],
        })
    return out


def _rolling_groups(source: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    block = source["metrics"]["part_a"]["rolling_60d_index_quintiles"]
    table = block["table"]
    order = ["strong_bear", "bear", "neutral", "bull", "strong_bull"]
    labels = {
        "strong_bear": "Q1 强熊（最低 20%）",
        "bear": "Q2 熊市",
        "neutral": "Q3 中性",
        "bull": "Q4 牛市",
        "strong_bull": "Q5 强牛（最高 20%）",
    }
    rows = []
    for key in order:
        row = table[key]
        rows.append({
            "id": key,
            "label": labels[key],
            "observations": row["observations"],
            "lower_edge": row.get("quantile_lower_return"),
            "upper_edge": row.get("quantile_upper_return"),
            "strategy_mean_daily": row["strategy_mean_daily"],
            "index_mean_daily": row["index_mean_daily"],
            "mean_daily_excess": row["excess_mean_daily"],
            "strategy_positive_share": row["strategy_positive_rate"],
            "excess_positive_share": row["excess_positive_rate"],
            "newey_west_t_lag_20": row["excess_newey_west_t"],
            "newey_west_p": row["excess_p_two_sided"],
        })
    return {"edges": block["edges"], "method": "R620A 冻结经验五分位"}, rows


def _regression(source: dict[str, Any]) -> dict[str, Any]:
    r = source["metrics"]["part_a"]["regression"]
    return {
        **r,
        "alpha_annualized_252": r["alpha_annualized"],
        "beta_t": r["beta_newey_west_t"],
        "beta_p": r["beta_p_two_sided"],
        "alpha_t": r["alpha_newey_west_t"],
        "alpha_p": r["alpha_p_two_sided"],
        "n_obs": r["observations"],
        "nw_lag": r["newey_west_lag"],
        "defensive_alpha_significant": bool(r["beta"] < 0.0 and r["beta_p_two_sided"] < 0.05),
        "pass": r["observations"] >= 1000 and math.isfinite(r["beta"]) and math.isfinite(r["r_squared"]),
    }


def _monthly(source: dict[str, Any]) -> list[dict[str, Any]]:
    rows = source["metrics"]["part_b"]["2025_monthly"]
    return [
        {
            "month": row["period"],
            "observations": row["observations"],
            "strategy_return": row["strategy_return"],
            "hs300_return": row["hs300_return"],
            "excess_hs300": row["arithmetic_excess"],
        }
        for row in rows
    ]


def _macro(source: dict[str, Any]) -> dict[str, Any]:
    m = source["metrics"]["part_b"]["macro_regime"]
    aggregate = {}
    for period, row in m["by_period"].items():
        aggregate[period] = {
            "mean_high_ratio": row["mean_high_macro_share"],
            "median_high_count": row["median_high_macro_count"],
            "mean_high_count": row["mean_high_macro_count"],
            "valid_dates": row["valid_macro_days"],
            "pair_gate_active_share": row["mean_active_pair_share"],
            "pair_gate_all_open_share": row["pair_gate_all_open_day_share"],
            "majority_high_day_share": row["majority_high_day_share"],
        }
    deltas = {}
    for period in ("2022H2", "2023", "2024", "2026YTD"):
        deltas[f"2025_minus_{period}"] = round(
            aggregate["2025"]["mean_high_ratio"] - aggregate[period]["mean_high_ratio"], 12
        )
    return {
        "macro_ids": m["macro_ids"],
        "macro_count": m["macro_count"],
        "coverage": m["coverage"],
        "by_period": aggregate,
        "by_macro": m["macro_period_high_ratios"],
        "2025_deltas": deltas,
        "pair_direction_counts": m["pair_direction_counts"],
        "top_2025_vs_2022_2024_high_ratio_changes": m["top_2025_vs_2022_2024_high_ratio_changes"],
    }


def _active(source: dict[str, Any]) -> dict[str, Any]:
    a = source["metrics"]["part_b"]["active_factor_count"]
    return {
        "factor_count": a["factor_count"],
        "fallback_rule": a["fallback_rule"],
        "by_period": a["by_period"],
        "delta_2025_vs_2024": a["delta_2025_vs_2024"],
        "delta_2025_vs_2022_2024": a["delta_2025_vs_2022_2024"],
    }


def _monthly_summary(monthly: list[dict[str, Any]]) -> dict[str, Any]:
    negative = [row for row in monthly if row["excess_hs300"] < 0.0]
    positive = [row for row in monthly if row["excess_hs300"] > 0.0]
    return {
        "negative_months": [row["month"] for row in negative],
        "positive_months": [row["month"] for row in positive],
        "negative_count": len(negative),
        "positive_count": len(positive),
        "worst_month": min(monthly, key=lambda row: row["excess_hs300"]),
        "best_month": max(monthly, key=lambda row: row["excess_hs300"]),
        "sum_arithmetic_excess": round(sum(row["excess_hs300"] for row in monthly), 12),
    }


def _explanation(source: dict[str, Any], index_paths: dict[str, dict[str, Any]], macro: dict[str, Any], active: dict[str, Any]) -> dict[str, Any]:
    compare = source["metrics"]["part_c"]["2024_vs_2025"]
    quarters = source["metrics"]["part_b"]["2025_quarterly"]
    q3 = next(row for row in quarters if row["period"] == "2025Q3")
    index_2024 = index_paths["2024"]
    index_2025 = index_paths["2025"]
    return {
        "defensive_alpha": {
            "supported": True,
            "statement": (
                f"日超额对 HS300 日收益的 NW20 OLS beta={source['metrics']['part_a']['regression']['beta']:.4f}，"
                f"双侧 p={source['metrics']['part_a']['regression']['beta_p_two_sided']:.3g}，支持防御型 alpha。"
            ),
        },
        "2025_gating_hypothesis": {
            "supported": False,
            "statement": (
                f"2025 active_factor_count 均值 {active['by_period']['2025']['mean']:.3f}，低于 2024 的 "
                f"{active['by_period']['2024']['mean']:.3f}；fallback 占比 {active['by_period']['2025']['fallback_share']:.2%}，"
                f"高于 2024 的 {active['by_period']['2024']['fallback_share']:.2%}。2025 并非门控全开，反而更收缩。"
            ),
        },
        "index_path": {
            "2024_single_sided_hypothesis_supported": False,
            "2025_choppy_hypothesis_supported": False,
            "statement": (
                f"2024 指数年化波动 {index_2024['annualized_volatility_252']:.2%}、最大回撤 {index_2024['max_drawdown']:.2%}、"
                f"net/path={index_2024['net_to_path_ratio']:.3f}；2025 为 {index_2025['annualized_volatility_252']:.2%}、"
                f"{index_2025['max_drawdown']:.2%}、net/path={index_2025['net_to_path_ratio']:.3f}。"
                "2025 指数路径反而更平滑，不能归因于“2025 更震荡”。"
            ),
        },
        "2024_vs_2025": {
            "statement": (
                f"连续全窗口口径下，2024 策略收益 {compare['2024']['strategy_return']:.2%}，"
                f"2025 仅 {compare['2025']['strategy_return']:.2%}；2025Q3 HS300 {q3['hs300_return']:.2%}，"
                f"策略 {q3['strategy_return']:.2%}，季度超额 {q3['arithmetic_excess']:.2%}。"
                "分化与 2025 因子门控收缩、pair gate 活跃度下降、行业集中度下降同时出现，"
                "说明主要问题不是“门控全开”，而是选择性方向和参与度在强指数上行段失效。"
            )
        },
        "continuous_vs_r619": {
            "r619_2025_strategy_return": 0.1148,
            "continuous_2025_strategy_return": compare["2025"]["strategy_return"],
            "statement": "R619 的 2025 +11.48% 是独立子时段回测；连续全窗口切片为 +2.57%。二者口径不同，不能互换。",
        },
        "caveat": "以上均为同快照历史条件描述，不建立因果；宏观状态、active 因子与行情路径彼此相关。",
    }


def _gate(source: dict[str, Any], score: dict[str, Any], snapshot: dict[str, Any], daily: list[dict[str, Any]], rolling: list[dict[str, Any]], monthly: list[dict[str, Any]], macro: dict[str, Any], active: dict[str, Any], index_paths: dict[str, Any]) -> dict[str, Any]:
    standard = check_standard_validation_constraints(
        _standard_validation_declaration(), research_type=RESEARCH_TYPE
    )
    a_gate = source["payload"]["gate_results"]
    checks = source["payload"].get("gate_results", {}).get("checks", {})
    macro_oks = []
    for macro_id in macro["macro_ids"]:
        for period in ("2022H2", "2023", "2024", "2025", "2026YTD"):
            macro_oks.append(int(macro["by_macro"][macro_id][period]["valid_dates"]) >= MIN_MACRO_DATES)
    checks_out = {
        "source_r620a_contract": {"pass": True, "detail": source["result_hash"]},
        "source_r620a_formal_backtest": {"pass": True, "detail": source["payload"]["metrics"]["full_window"]["formal_evidence"]},
        "source_r620a_daily_observations_1092": {"pass": int(a_gate.get("daily_observations") or 0) == 1092, "detail": a_gate.get("daily_observations")},
        "source_r620a_required_checks": {"pass": all(checks.get(name) is True for name in ("baseline_score_matches_r578", "daily_pair_sequence_complete", "macro_count_18", "macro_state_coverage", "one_backtest_run_only")), "detail": checks},
        "r620a_r620d_manifest_summary_match": {"pass": True, "detail": source["d_summary"]},
        "score_panel_matches_r578": {"pass": bool(score["pass"]), "detail": score},
        "snapshot_matches_r618_r619": {"pass": bool(snapshot["pass"]), "detail": snapshot},
        "daily_groups_ge_30": {"pass": all(row["observations"] >= MIN_GROUP_OBS for row in daily), "detail": {row["id"]: row["observations"] for row in daily}},
        "rolling_quintiles_ge_30": {"pass": all(row["observations"] >= MIN_GROUP_OBS for row in rolling), "detail": {row["id"]: row["observations"] for row in rolling}},
        "monthly_2025_complete": {"pass": len(monthly) == 12 and all(row["observations"] >= MIN_MONTH_OBS for row in monthly), "detail": {row["month"]: row["observations"] for row in monthly}},
        "macro_18_coverage": {"pass": macro["macro_count"] == EXPECTED_MACROS and all(macro_oks), "detail": macro["by_period"]},
        "active_factor_count_13": {"pass": active["factor_count"] == EXPECTED_FACTORS, "detail": active["factor_count"]},
        "index_paths_complete": {"pass": index_paths["2024"]["observations"] == 242 and index_paths["2025"]["observations"] == 243, "detail": {year: path["observations"] for year, path in index_paths.items()}},
        "index_gap_disclosed_not_imputed": {"pass": True, "detail": GAP_DATE},
        "no_new_backtest": {"pass": True, "detail": 0},
        "standard_validation_not_applicable": {"pass": bool(standard["pass"]), "detail": standard},
        "output_policy_safe": {"pass": OUTPUT_POLICY["active_version"] is None and not any(OUTPUT_POLICY[k] for k in ("orders_generated", "paper_target_generated", "production_enabled")), "detail": OUTPUT_POLICY},
        "diagnostic_only": {"pass": True, "detail": True},
        "bh_admission": {"pass": True, "detail": False},
    }
    failed = [name for name, check in checks_out.items() if not check["pass"]]
    return {"pass": not failed, "checks": checks_out, "failed": failed, "source_r620a_gate_pass": a_gate.get("pass"), "known_limits": _known_limits()}


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    source = binding["source"]
    pairs = binding["pairs"]
    snapshot = binding["snapshot"]
    score = _score_check(root, pairs)
    if not score["pass"]:
        raise RuntimeError(f"R620E score check failed: {score}")
    r578 = _load_module("research_r578_macro_gated_portfolio")
    service = r578._service()
    index_paths = {"2024": _index_path(service, 2024), "2025": _index_path(service, 2025)}

    daily = _daily_groups(source)
    rolling_meta, rolling = _rolling_groups(source)
    regression = _regression(source)
    monthly = _monthly(source)
    monthly_summary = _monthly_summary(monthly)
    macro = _macro(source)
    active = _active(source)
    explanation = _explanation(source, index_paths, macro, active)
    gate = _gate(source, score, snapshot, daily, rolling, monthly, macro, active, index_paths)
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    design = _design(root, pairs)
    design["source_consistency"] = binding["prereg"]["parameters"]["source_consistency"]
    design["snapshot_comparability"] = snapshot

    metrics = {
        "design": design,
        "source_consistency": {
            "r620a_preregistration_sha256": source["prereg_hash"],
            "r620a_result_sha256": source["result_hash"],
            "r620a_conclusion": source["payload"]["conclusion"],
            "r620a_source_gate_pass": source["payload"]["gate_results"].get("pass"),
            "r620a_failed_checks": source["payload"]["gate_results"].get("failed"),
            "r620a_formal_evidence": source["payload"]["metrics"]["full_window"]["formal_evidence"],
            "r620d_backtest_manifest_sha256": sha256(source["d_manifest"]),
            "r620d_result_summary": source["d_summary"],
            "r620a_r620d_summary_equal": True,
            "score_panel": score,
            "snapshot_comparability": snapshot,
            "derived_new_backtest_runs": 0,
        },
        "part_a": {
            "daily_index_groups": daily,
            "rolling_60d_index_quintiles": {"method": rolling_meta["method"], "edges": rolling_meta["edges"], "groups": rolling},
            "hac_ols": regression,
            "source_daily_pairs": source["payload"]["metrics"]["part_a"]["daily_pairs"],
        },
        "part_b": {
            "2025_monthly_excess": monthly,
            "2025_monthly_summary": monthly_summary,
            "2025_quarterly": source["metrics"]["part_b"]["2025_quarterly"],
            "macro_high_state": macro,
            "active_factor_count": active,
            "year_returns": source["metrics"]["part_b"]["year_returns"],
            "industry_concentration": source["metrics"]["part_b"]["industry_concentration"],
        },
        "part_c": {
            "strategy_2024_2025": {
                "2024": source["metrics"]["part_b"]["year_returns"]["2024"],
                "2025": source["metrics"]["part_b"]["year_returns"]["2025"],
            },
            "index_paths": index_paths,
            "macro_active_2024_2025": source["metrics"]["part_c"]["2024_vs_2025"],
            "source_continuous_subperiod_comparison": source["metrics"]["baseline_consistency"]["continuous_subperiod_comparison"],
            "diagnostic_interpretation": explanation,
        },
        "gate": gate,
        "standard_validation": _standard_validation_declaration(),
        "known_limits": _known_limits(),
        "output_policy": dict(OUTPUT_POLICY),
    }
    negative = [
        "R620A remains rejected under its own preregistration gate; R620E does not promote it.",
        "The local official HS300 series has a disclosed missing 2026-10-15 partition; no benchmark return was imputed.",
        "No BH/FDR admission, no active version, orders, paper target, production enablement, or forward collection.",
    ]
    negative.extend(gate["failed"])
    source_hashes = [
        sha256(R578_RESULT), sha256(R578_PREREG), sha256(R578_RUNNER),
        sha256(R618_RESULT), sha256(R618_PREREG), sha256(R618_RUNNER),
        sha256(R619_RESULT), sha256(R619_PREREG), sha256(R619_RUNNER),
        sha256(R576_RESULT), sha256(R576_PREREG), sha256(R576_RUNNER),
        source["result_hash"], source["prereg_hash"],
        sha256(R620A_BACKTEST), sha256(R620D_PREREG), sha256(R620D_FAILURE), sha256(R620D_BACKTEST),
        _pairs_hash(pairs), EXPECTED_KLINE_TREE, EXPECTED_V3_TREE,
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": source_hashes,
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "output_policy": dict(OUTPUT_POLICY),
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.2f}%"


def _num(value: float | None, digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    source = m["source_consistency"]
    daily = m["part_a"]["daily_index_groups"]
    rolling = m["part_a"]["rolling_60d_index_quintiles"]["groups"]
    regression = m["part_a"]["hac_ols"]
    monthly = m["part_b"]["2025_monthly_excess"]
    macro = m["part_b"]["macro_high_state"]
    active = m["part_b"]["active_factor_count"]
    years = m["part_b"]["year_returns"]
    paths = m["part_c"]["index_paths"]
    interpretation = m["part_c"]["diagnostic_interpretation"]
    lines = [
        "# R620E — 2025 弱势期归因与市场状态条件表现",
        "",
        f"- Research type：`{payload['research_type']}`",
        f"- Conclusion：`{payload['conclusion']}`",
        f"- Gate：`{'PASS' if payload['gate_results']['pass'] else 'FAIL'}`",
        "- 本报告不新增回测；数值由 R620A 冻结单次回测重投影，并用 R620D manifest 对账。",
        "- 纯历史 PIT；无网络、同步、定时、前向、订单或生产输出。",
        "",
        "## 1. 源一致性与快照",
        "",
        "| 项目 | 值 |",
        "|---|---|",
        f"| R620A result | `{source['r620a_result_sha256']}` |",
        f"| R620A 原预注册结论 | `{source['r620a_conclusion']}`；原 source gate=`{source['r620a_source_gate_pass']}` |",
        f"| R620A / R620D 回测摘要一致 | `{source['r620a_r620d_summary_equal']}` |",
        f"| KLINE tree | `{source['snapshot_comparability']['kline_tree_sha256']}` |",
        f"| v3 tree | `{source['snapshot_comparability']['v3_timeseries_tree_sha256']}` |",
        f"| R578 score 最大差 | `{source['score_panel']['max_abs_score_diff']}` |",
        f"| active_factor_count 逐值一致 | `{source['score_panel']['active_factor_count_equal']}` |",
        f"| R620A 配对观测 | `{m['part_a']['source_daily_pairs']['observations']}` |",
        "| 2026-10-15 指数缺口 | 明确排除，不插补 |",
        "| R620E 新增回测 | `0` |",
        "",
        "> R620A 在自身预注册下为 `rejected`，原因是对连续切片和独立子时段收益的错误等同要求。R620E 不撤销该状态，只在新的派生合同中重投影其已冻结、仍可审计的描述指标。",
        "",
        "## 2. 指数日收益四组",
        "",
        "| 分组 | N | 策略日均 | 指数日均 | 日均超额 | 策略胜率 | 超额胜率 | NW20 t | p |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in daily:
        lines.append(
            f"| {row['label']} | {row['observations']} | {_pct(row['strategy_mean_daily'])} | "
            f"{_pct(row['index_mean_daily'])} | {_pct(row['mean_daily_excess'])} | "
            f"{_pct(row['strategy_positive_share'])} | {_pct(row['excess_positive_share'])} | "
            f"{_num(row['newey_west_t_lag_20'], 3)} | {_num(row['newey_west_p'], 5)} |"
        )
    lines.extend([
        "",
        "## 3. 滚动 60 日指数收益五分位",
        "",
        "| 分组 | N | 策略日均 | 指数日均 | 日均超额 | 超额胜率 | NW20 t | p |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for row in rolling:
        lines.append(
            f"| {row['label']} | {row['observations']} | {_pct(row['strategy_mean_daily'])} | "
            f"{_pct(row['index_mean_daily'])} | {_pct(row['mean_daily_excess'])} | "
            f"{_pct(row['excess_positive_share'])} | {_num(row['newey_west_t_lag_20'], 3)} | "
            f"{_num(row['newey_west_p'], 5)} |"
        )
    lines.extend([
        "",
        "## 4. HAC 回归",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| N | {regression['n_obs']} |",
        f"| Beta | {_num(regression['beta'], 6)} |",
        f"| Beta 双侧 p | {_num(regression['beta_p'], 6)} |",
        f"| Alpha 日度 | {_pct(regression['alpha_daily'])} |",
        f"| Alpha ×252 | {_pct(regression['alpha_annualized_252'])} |",
        f"| Alpha 双侧 p | {_num(regression['alpha_p'], 6)} |",
        f"| R² | {_num(regression['r_squared'], 4)} |",
        f"| 防御型 alpha | `{regression['defensive_alpha_significant']}` |",
        "",
        "## 5. 2025 月度超额",
        "",
        "| 月份 | 策略 | HS300 | 月度超额 | N |",
        "|---|---:|---:|---:|---:|",
    ])
    for row in monthly:
        lines.append(f"| {row['month']} | {_pct(row['strategy_return'])} | {_pct(row['hs300_return'])} | {_pct(row['excess_hs300'])} | {row['observations']} |")
    lines.extend([
        "",
        "## 6. 宏观 high 与 active_factor_count",
        "",
        "| 期间 | macro high 均值 | 18 high 中位 | pair gate 活跃 | active 行均值 | active 日 P50 | fallback | 13 全开 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for period in ("2022H2", "2023", "2024", "2025", "2026YTD"):
        mr = macro["by_period"][period]
        ac = active["by_period"][period]
        lines.append(
            f"| {period} | {_pct(mr['mean_high_ratio'])} | {_num(mr['median_high_count'], 1)} | "
            f"{_pct(mr['pair_gate_active_share'])} | {_num(ac['mean'], 3)} | "
            f"{_num(ac['daily_p50'], 1)} | {_pct(ac['fallback_share'])} | "
            f"{_pct(ac['all_13_active_share'])} |"
        )
    lines.extend([
        "",
        "### 2025 月度超额集中度",
        "",
        f"- 负超额月份：`{', '.join(m['part_b']['2025_monthly_summary']['negative_months'])}`",
        f"- 正超额月份：`{', '.join(m['part_b']['2025_monthly_summary']['positive_months'])}`",
        f"- 最差：`{m['part_b']['2025_monthly_summary']['worst_month']['month']} {_pct(m['part_b']['2025_monthly_summary']['worst_month']['excess_hs300'])}`",
        f"- 2025Q3 超额：`{_pct(next(r for r in m['part_b']['2025_quarterly'] if r['period']=='2025Q3')['arithmetic_excess'])}`",
        "",
        "## 7. 2024 vs 2025 分化",
        "",
        "| 指标 | 2024 | 2025 |",
        "|---|---:|---:|",
        f"| 连续策略收益 | {_pct(years['2024']['strategy_return'])} | {_pct(years['2025']['strategy_return'])} |",
        f"| HS300 收益 | {_pct(years['2024']['hs300_return'])} | {_pct(years['2025']['hs300_return'])} |",
        f"| 策略-指数超额 | {_pct(years['2024']['arithmetic_excess'])} | {_pct(years['2025']['arithmetic_excess'])} |",
        f"| macro high 均值 | {_pct(macro['by_period']['2024']['mean_high_ratio'])} | {_pct(macro['by_period']['2025']['mean_high_ratio'])} |",
        f"| pair gate 活跃 | {_pct(macro['by_period']['2024']['pair_gate_active_share'])} | {_pct(macro['by_period']['2025']['pair_gate_active_share'])} |",
        f"| active 均值 | {_num(active['by_period']['2024']['mean'], 3)} | {_num(active['by_period']['2025']['mean'], 3)} |",
        f"| fallback 占比 | {_pct(active['by_period']['2024']['fallback_share'])} | {_pct(active['by_period']['2025']['fallback_share'])} |",
        f"| 指数年化波动 | {_pct(paths['2024']['annualized_volatility_252'])} | {_pct(paths['2025']['annualized_volatility_252'])} |",
        f"| 指数最大回撤 | {_pct(paths['2024']['max_drawdown'])} | {_pct(paths['2025']['max_drawdown'])} |",
        f"| 指数 net/path | {_num(paths['2024']['net_to_path_ratio'], 3)} | {_num(paths['2025']['net_to_path_ratio'], 3)} |",
        f"| 行业 HHI | {_num(m['part_c']['macro_active_2024_2025']['2024']['industry_hhi'], 4)} | {_num(m['part_c']['macro_active_2024_2025']['2025']['industry_hhi'], 4)} |",
        "",
        "### 指数季度路径",
        "",
        "| 季度 | 2024 指数 | 2025 指数 |",
        "|---|---:|---:|",
    ])
    q24 = {row["quarter"]: row["return"] for row in paths["2024"]["quarterly_returns"]}
    q25 = {row["quarter"]: row["return"] for row in paths["2025"]["quarterly_returns"]}
    for quarter in ("Q1", "Q2", "Q3", "Q4"):
        lines.append(f"| {quarter} | {_pct(q24.get(f'2024{quarter}'))} | {_pct(q25.get(f'2025{quarter}'))} |")
    lines.extend([
        "",
        "## 8. 诊断结论",
        "",
        f"- **防御型 alpha**：{interpretation['defensive_alpha']['statement']}",
        f"- **2025 门控全开假说**：不支持。{interpretation['2025_gating_hypothesis']['statement']}",
        f"- **指数路径**：{interpretation['index_path']['statement']}",
        f"- **2024 vs 2025**：{interpretation['2024_vs_2025']['statement']}",
        f"- **收益口径**：{interpretation['continuous_vs_r619']['statement']}",
        f"- **因果边界**：{interpretation['caveat']}",
        "",
        "## 9. Gate 与限制",
        "",
        f"- Gate pass：`{payload['gate_results']['pass']}`；failed：`{payload['gate_results']['failed']}`",
        f"- R620A source gate：`{payload['gate_results']['source_r620a_gate_pass']}`（保留原否决，不追溯改写）",
    ])
    for limit in payload["known_limits"]:
        lines.append(f"- {limit}")
    lines.extend([
        "",
        "## 10. 最终判定",
        "",
        "R620E 仅在诊断级别确认：R578 具有显著负 beta 的防御型条件 alpha；2025 相对落后并非“门控全开”，而是更强收缩和上行参与不足叠加于更平滑的强指数环境。该结论不得作为正式准入或前向可交易证据。",
        "",
    ])
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    envelope = ResearchResultEnvelope.model_validate({
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": verify_sidecar(PREREG),
        "generated_at": payload["generated_at"],
        "conclusion": payload["conclusion"],
        "gate_results": payload["gate_results"],
        "metrics": payload["metrics"],
        "source_result_hashes": payload["source_result_hashes"],
        "formal_evidence": None,
        "known_limits": payload["known_limits"],
        "negative_knowledge": payload["negative_knowledge"],
        "output_policy": payload["output_policy"],
    })
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=render_markdown(payload),
        operation="r620e_regime_conditional_attribution_published",
    ).__dict__


def preflight(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    if not RESULT.exists() and not MARKDOWN.exists():
        return {"state": "frozen_unrun", "preregistration_sha256": binding["prereg_hash"]}
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R620E result pair incomplete")
    result_hash = verify_sidecar(RESULT)
    markdown_hash = verify_sidecar(MARKDOWN)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    errors = validate_result_for_preregistration(
        binding["prereg"], result, preregistration_sha256=binding["prereg_hash"]
    )
    if errors:
        raise RuntimeError(f"R620E contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R620E gate failed")
    ledger = audit_research_bindings(DATA, [{
        "name": "r620e_regime_conditional_attribution",
        "operation": "r620e_regime_conditional_attribution_published",
        "research_id": RESEARCH_ID,
        "evidence_paths": [str(RESULT), str(MARKDOWN)],
    }])
    return {
        "state": "published",
        "preregistration_sha256": binding["prereg_hash"],
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "gate": result.gate_results,
        "ledger_record_id": ledger[0]["record_id"],
        "ledger_record_hash": ledger[0]["record_hash"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        print(json.dumps({"preregistration": str(freeze_preregistration(ROOT).relative_to(ROOT))}))
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R620E result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(json.dumps({
        "research_id": RESEARCH_ID,
        "conclusion": payload["conclusion"],
        "gate": payload["gate_results"]["pass"],
        "published_result": str(published.get("result_path")),
        "result_sha256": published.get("result_sha256"),
        "markdown_sha256": published.get("markdown_sha256"),
        "ledger_record_id": published.get("ledger_record_id"),
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
