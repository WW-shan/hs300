#!/usr/bin/env python3
"""R620-T53B: R620E 冻结诊断的最终合同封装（只读、不回测）。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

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
RESEARCH_ID = "R620-T53B"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r620_t53b_final_diagnostic_preregistration.json"
)
RUNNER = "scripts/research_r620_t53b_final_diagnostic.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r620_t53b_final_diagnostic_result.json"
MARKDOWN = RESEARCH / "r620_t53b_final_diagnostic_result.md"

R620E_RUNNER = ROOT / "scripts" / "research_r620e_regime_conditional_attribution.py"
R620E_PREREG = RESEARCH / "r620e_regime_conditional_attribution_preregistration.json"
R620E_RESULT = RESEARCH / "r620e_regime_conditional_attribution_result.json"
R620E_MARKDOWN = RESEARCH / "r620e_regime_conditional_attribution_result.md"
R619_PREREG = RESEARCH / "r619_factor_ablation_subperiod_preregistration.json"
R619_RESULT = RESEARCH / "r619_factor_ablation_subperiod_result.json"

INPUTS = {
    "r620e_runner": R620E_RUNNER,
    "r620e_preregistration": R620E_PREREG,
    "r620e_result": R620E_RESULT,
    "r620e_markdown": R620E_MARKDOWN,
    "r619_preregistration": R619_PREREG,
    "r619_result": R619_RESULT,
}

OUTPUT_POLICY = {
    "active_version": None,
    "orders_generated": False,
    "paper_target_generated": False,
    "production_enabled": False,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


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


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    return {
        name: sha256(root / path.relative_to(ROOT))
        for name, path in INPUTS.items()
    }


def _load_r620e(root: Path = ROOT) -> dict[str, Any]:
    prereg_path = root / R620E_PREREG.relative_to(ROOT)
    result_path = root / R620E_RESULT.relative_to(ROOT)
    prereg_hash = verify_sidecar(prereg_path)
    result_hash = verify_sidecar(result_path)
    prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    result = ResearchResultEnvelope.model_validate_json(result_path.read_bytes())
    errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"R620E source contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R620E source gate is not pass")
    if result.conclusion != "diagnostic_only":
        raise RuntimeError("R620E source conclusion is not diagnostic_only")
    if prereg.runner_sha256 != sha256(root / R620E_RUNNER.relative_to(ROOT)):
        raise RuntimeError("R620E source runner hash mismatch")
    return {
        "prereg_hash": prereg_hash,
        "result_hash": result_hash,
        "markdown_hash": verify_sidecar(root / R620E_MARKDOWN.relative_to(ROOT)),
        "prereg": prereg,
        "result": result,
    }


def _standard_validation() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "只读封装 R620E 冻结诊断；不生成新收益路径或合成压力结论",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "无参数搜索；上游参数冻结",
        },
        "artifacts": [],
    }


def _known_limits() -> list[str]:
    return [
        "R620-T53B 是 diagnostic_simulation，只读绑定 R620E，不是 project_formal、策略准入或前向 OOS。",
        "本封装不新增任何回测；全部收益、分组、回归、月度、宏观与 active_factor_count 指标均继承 R620E 不可变结果。",
        "R620E 本身保留上游 R620A 的 rejected 状态作为负知识；R620-T53B 不追溯改写任何失败或否决。",
        "本地官方 HS300 日线缺 2026-10-15 分区；上游以 1092 个可配对官方指数日完成分析，本封装不插补该收益。",
        "R619 独立子时段与连续全窗口切片口径不同：2025 分别为 +11.48% 与 +2.57%，禁止混用。",
        "条件 beta、alpha、宏观状态与指数路径不证明因果；HS300 成分/行业为重建代理，含幸存者偏差。",
        "不做 BH/FDR 准入，不生成 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取。",
    ]


def _design(root: Path = ROOT) -> dict[str, Any]:
    e = _load_r620e(root)
    return {
        "design_version": "r620_t53b_frozen_projection_v1",
        "question": e["prereg"].question,
        "hypothesis": e["prereg"].hypothesis,
        "source_research_ids": ["R620E", "R620A", "R620D", "R619", "R618", "R578", "R576"],
        "source_hashes": _input_hashes(root),
        "source_result_hashes": {
            "r620e_preregistration_sha256": e["prereg_hash"],
            "r620e_result_sha256": e["result_hash"],
            "r620e_markdown_sha256": e["markdown_hash"],
        },
        "method": (
            "只读加载并验证 R620E 预注册、结果和 Markdown；不调用任何回测入口；"
            "把 R620E 的已冻结指标原样投影到最终不可变诊断结果。"
        ),
        "window": {"start": "2022-05-05", "end": "2026-11-05"},
        "run_policy": {
            "new_backtest_runs": 0,
            "source_backtest_runs": 1,
            "cost": "2x",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
            "leverage": "none",
        },
        "daily_group_policy": "inherited_from_r620e_frozen_result",
        "rolling_60d_policy": "inherited_r620a_preregistered_empirical_quintiles",
        "regression_policy": "inherited_nw20_ols_two_sided_p",
        "monthly_policy": "inherited_2025_calendar_month_compound",
        "macro_policy": "inherited_18_macro_T_minus_1_training_median",
        "active_factor_policy": "inherited_R578_active_factor_count",
        "standard_validation": _standard_validation(),
        "gates": {
            "known_limits": _known_limits(),
            "source_e_contract_valid": True,
            "source_e_gate_pass": True,
            "new_backtest_runs": 0,
            "diagnostic_only": True,
            "bh_admission": False,
            "output_policy_safe": True,
        },
        "falsification_checks": [
            "若 R620E sidecar、预注册、结果合同或 Gate 任一失败，本封装 fail-closed。",
            "若 R620E 结果不是 diagnostic_only，本封装不得发布。",
            "若 R620E 新增回测字段非 0，或宏/分组/月度覆盖不足，本封装失败。",
            "若输出策略非全 false/null 或出现前向/生产输出，本封装失败。",
        ],
        "output_policy": dict(OUTPUT_POLICY),
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    e = _load_r620e(root)
    design = _design(root)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r620e_to_2026_11_05",
        "input_hashes": _input_hashes(root),
        "parameters": design,
        "sample": {
            "source_result": str(R620E_RESULT.relative_to(ROOT)),
            "source_preregistration": str(R620E_PREREG.relative_to(ROOT)),
            "source_markdown": str(R620E_MARKDOWN.relative_to(ROOT)),
            "source_result_sha256": e["result_hash"],
            "pit_end": "2026-11-05",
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
    prereg_path = root / RESEARCH_PREREGISTRATION
    prereg_hash = verify_sidecar(prereg_path)
    prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R620-T53B runner hash mismatch")
    for name, expected in prereg.input_hashes.items():
        if sha256(root / INPUTS[name].relative_to(ROOT)) != expected:
            raise RuntimeError(f"R620-T53B input changed: {name}")
    if prereg.parameters != _design(root):
        raise RuntimeError("R620-T53B design changed after freeze")
    e = _load_r620e(root)
    return {"prereg_hash": prereg_hash, "prereg": prereg, "r620e": e}


def _gate(e: dict[str, Any]) -> dict[str, Any]:
    checks = e["result"].gate_results.get("checks") or {}
    standard = check_standard_validation_constraints(
        _standard_validation(), research_type=RESEARCH_TYPE
    )
    required = (
        "source_r620a_contract",
        "source_r620a_formal_backtest",
        "source_r620a_daily_observations_1092",
        "source_r620a_required_checks",
        "r620a_r620d_manifest_summary_match",
        "score_panel_matches_r578",
        "snapshot_matches_r618_r619",
        "daily_groups_ge_30",
        "rolling_quintiles_ge_30",
        "monthly_2025_complete",
        "macro_18_coverage",
        "active_factor_count_13",
        "index_paths_complete",
        "index_gap_disclosed_not_imputed",
        "no_new_backtest",
    )
    out = {
        "source_e_contract": {"pass": True, "detail": e["result_hash"]},
        "source_e_gate": {"pass": e["result"].gate_results.get("pass") is True, "detail": e["result"].gate_results.get("failed")},
        "source_e_required_checks": {"pass": all(checks.get(name, {}).get("pass") is True for name in required), "detail": {name: checks.get(name, {}).get("pass") for name in required}},
        "no_new_backtest": {"pass": checks.get("no_new_backtest", {}).get("pass") is True, "detail": 0},
        "standard_validation": {"pass": standard["pass"], "detail": standard},
        "output_policy_safe": {
            "pass": OUTPUT_POLICY["active_version"] is None and not any(OUTPUT_POLICY[key] for key in ("orders_generated", "paper_target_generated", "production_enabled")),
            "detail": OUTPUT_POLICY,
        },
        "diagnostic_only": {"pass": True, "detail": True},
        "bh_admission": {"pass": True, "detail": False},
    }
    failed = [name for name, check in out.items() if not check["pass"]]
    return {"pass": not failed, "checks": out, "failed": failed, "known_limits": _known_limits()}


def run_study(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root)
    e = binding["r620e"]
    gate = _gate(e)
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    design = _design(root)
    metrics = json.loads(json.dumps(e["result"].metrics, ensure_ascii=False))
    metrics["design"] = design
    metrics["source_consistency"] = {
        "r620e_preregistration_sha256": e["prereg_hash"],
        "r620e_result_sha256": e["result_hash"],
        "r620e_markdown_sha256": e["markdown_hash"],
        "r620e_gate_pass": e["result"].gate_results.get("pass"),
        "r620e_conclusion": e["result"].conclusion,
        "new_backtest_runs": 0,
    }
    metrics["gate"] = gate
    metrics["standard_validation"] = _standard_validation()
    metrics["known_limits"] = _known_limits()
    metrics["output_policy"] = dict(OUTPUT_POLICY)
    upstream_hashes = list(e["result"].source_result_hashes)
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": [e["prereg_hash"], e["result_hash"], *upstream_hashes],
        "formal_evidence": None,
        "known_limits": _known_limits(),
        "negative_knowledge": [
            *e["result"].negative_knowledge,
            "R620-T53B does not alter R620E, R620A, R620D, or any prior failed/rejected round.",
        ],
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
    interp = m["part_c"]["diagnostic_interpretation"]
    lines = [
        "# R620-T53B — 2025 弱势期归因与市场状态条件表现",
        "",
        f"- Research type：`{payload['research_type']}`",
        f"- Conclusion：`{payload['conclusion']}`",
        f"- Gate：`{'PASS' if payload['gate_results']['pass'] else 'FAIL'}`",
        f"- R620E result：`{source['r620e_result_sha256']}`",
        "- 新增回测：`0`",
        "",
        "## 1. 指数日收益四组",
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
        "## 2. 滚动 60 日指数五分位",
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
        "## 3. 回归",
        "",
        f"- beta=`{_num(regression['beta'], 6)}`，双侧 p=`{_num(regression['beta_p'], 6)}`",
        f"- alpha 年化=`{_pct(regression['alpha_annualized_252'])}`，双侧 p=`{_num(regression['alpha_p'], 6)}`",
        f"- R²=`{_num(regression['r_squared'], 4)}`，N=`{regression['n_obs']}`，NW lag=`{regression['nw_lag']}`",
        f"- 防御型 alpha=`{regression['defensive_alpha_significant']}`",
        "",
        "## 4. 2025 月度超额",
        "",
        "| 月份 | 策略 | HS300 | 超额 | N |",
        "|---|---:|---:|---:|---:|",
    ])
    for row in monthly:
        lines.append(f"| {row['month']} | {_pct(row['strategy_return'])} | {_pct(row['hs300_return'])} | {_pct(row['excess_hs300'])} | {row['observations']} |")
    lines.extend([
        "",
        "## 5. 宏观与 active",
        "",
        "| 期间 | macro high 均值 | pair gate 活跃 | active 行均值 | active 日 P50 | fallback | 13 全开 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for period in ("2022H2", "2023", "2024", "2025", "2026YTD"):
        mr = macro["by_period"][period]
        ac = active["by_period"][period]
        lines.append(
            f"| {period} | {_pct(mr['mean_high_ratio'])} | {_pct(mr['pair_gate_active_share'])} | "
            f"{_num(ac['mean'], 3)} | {_num(ac['daily_p50'], 1)} | {_pct(ac['fallback_share'])} | "
            f"{_pct(ac['all_13_active_share'])} |"
        )
    lines.extend([
        "",
        "## 6. 2024 vs 2025",
        "",
        "| 指标 | 2024 | 2025 |",
        "|---|---:|---:|",
        f"| 连续策略收益 | {_pct(years['2024']['strategy_return'])} | {_pct(years['2025']['strategy_return'])} |",
        f"| HS300 | {_pct(years['2024']['hs300_return'])} | {_pct(years['2025']['hs300_return'])} |",
        f"| 超额 | {_pct(years['2024']['arithmetic_excess'])} | {_pct(years['2025']['arithmetic_excess'])} |",
        f"| 指数年化波动 | {_pct(paths['2024']['annualized_volatility_252'])} | {_pct(paths['2025']['annualized_volatility_252'])} |",
        f"| 指数最大回撤 | {_pct(paths['2024']['max_drawdown'])} | {_pct(paths['2025']['max_drawdown'])} |",
        f"| 指数 net/path | {_num(paths['2024']['net_to_path_ratio'], 3)} | {_num(paths['2025']['net_to_path_ratio'], 3)} |",
        f"| active 均值 | {_num(active['by_period']['2024']['mean'], 3)} | {_num(active['by_period']['2025']['mean'], 3)} |",
        f"| fallback | {_pct(active['by_period']['2024']['fallback_share'])} | {_pct(active['by_period']['2025']['fallback_share'])} |",
        "",
        "## 7. 结论",
        "",
        f"- **防御型 alpha**：{interp['defensive_alpha']['statement']}",
        f"- **门控全开假说**：不支持。{interp['2025_gating_hypothesis']['statement']}",
        f"- **指数路径**：{interp['index_path']['statement']}",
        f"- **2024 vs 2025**：{interp['2024_vs_2025']['statement']}",
        f"- **连续 vs R619**：{interp['continuous_vs_r619']['statement']}",
        f"- **因果边界**：{interp['caveat']}",
        "",
        "## 8. 限制",
        "",
    ])
    for limit in payload["known_limits"]:
        lines.append(f"- {limit}")
    lines.extend([
        "",
        "R620-T53B 是 R620E 的最终只读合同封装；不新增回测，不改变任何历史结论，保持 `diagnostic_only`，不得用于正式准入或前向可交易声明。",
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
        operation="r620_t53b_final_diagnostic_published",
    ).__dict__


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root)
    if not RESULT.exists() and not MARKDOWN.exists():
        return {"state": "frozen_unrun", "preregistration_sha256": binding["prereg_hash"]}
    if not RESULT.is_file() or not MARKDOWN.is_file():
        raise RuntimeError("R620-T53B result pair incomplete")
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256=binding["prereg_hash"]
    )
    if errors:
        raise RuntimeError(f"R620-T53B contract errors: {errors}")
    if result.gate_results.get("pass") is not True:
        raise RuntimeError("R620-T53B gate failed")
    ledger = audit_research_bindings(DATA, [{
        "name": "r620_t53b_final_diagnostic",
        "operation": "r620_t53b_final_diagnostic_published",
        "research_id": RESEARCH_ID,
        "evidence_paths": [str(RESULT), str(MARKDOWN)],
    }])
    return {
        "state": "published",
        "preregistration_sha256": binding["prereg_hash"],
        "result_sha256": verify_sidecar(RESULT),
        "markdown_sha256": verify_sidecar(MARKDOWN),
        "runner_sha256": sha256(Path(__file__).resolve()),
        "contract_errors": errors,
        "gate_pass": result.gate_results["pass"],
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
        raise FileExistsError("R620-T53B result already exists")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(json.dumps({
        "research_id": RESEARCH_ID,
        "conclusion": payload["conclusion"],
        "gate": payload["gate_results"]["pass"],
        "result_sha256": published.get("result_sha256"),
        "markdown_sha256": published.get("markdown_sha256"),
        "ledger_record_id": published.get("ledger_record_id"),
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
