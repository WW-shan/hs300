#!/usr/bin/env python3
"""R773A tests a tighter p8/c2 execution budget on the frozen R769 score."""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r578_macro_gated_portfolio as r578  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r769_k7_r711_risk_complement as r769  # noqa: E402

RESEARCH_ID = "R773A"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r773a_r769_p8c2"
RUNNER = "scripts/research_r773a_r769_p8c2_recovery.py"
TEST_FILE = "backend/tests/test_research_r773a_r769_p8c2.py"
PLAN = "docs/research-audits/2026-12-17-r773a-r769-p8c2-recovery-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
BASE = "r769_p10_c3"
CANDIDATE = "r769_p8_c2"
VARIANTS = (BASE, CANDIDATE)
WINDOW_COST_ROWS = (
    ("f1", "2x", "train_fold"),
    ("f2", "2x", "train_fold"),
    ("f3", "2x", "train_fold"),
    ("full", "2x", "outer"),
    ("full", "3x", "outer"),
    ("full", "5x", "outer"),
    ("train", "2x", "outer"),
    ("train", "3x", "outer"),
    ("validation", "2x", "outer"),
    ("validation", "3x", "outer"),
    ("recent", "2x", "outer"),
    ("recent", "3x", "outer"),
)
LIMITS = [
    "固定 R630 的 283 只股票；评分固定 R769 K7+R711，只改变 max_positions=8/industry_cap=2。",
    "top_rank=20、max_hold_days=60、stop_loss=-12%、equal、open_t+1、无杠杆、max_exposure=1.0 均冻结。",
    "p8/c2 是单一预注册执行假设，不是 max_positions/industry_cap 参数搜索；结果不扩展到 p9/p7 或 cap1。",
    "固定当前 283 只股票存在幸存者偏差；集中度提高会增加单一股票和行业风险；validation 期已反复使用。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r773_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R773A cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = RESEARCH_ID
    module.PREFIX = PREFIX
    module.RUNNER = RUNNER
    module.TEST_FILE = TEST_FILE
    module.PLAN = PLAN
    module.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    module.PREREG = PREREG
    module.CONTROL = BASE
    module.FACTOR_ID = "r769_k7_r711_score_execution_budget"
    module.CANDIDATE = CANDIDATE
    module.FORMULA = "R769 K7+R711 评分不变，仅把执行预算从 p10/c3 收紧到 p8/c2。"
    module.RAW_RANK_FIELD = "_r773_execution_budget"
    module.LIMITS = LIMITS
    return module


def _module():
    m = r769._base_module()
    m._module = r769._module_high(m)
    arm = m._module()
    arm.engine.CANDIDATE_VARIANT = CANDIDATE
    arm.engine.CONTROL_VARIANT = BASE
    arm.engine.VARIANTS = VARIANTS
    arm.engine.FACTOR_ID = "r769_k7_r711_score_execution_budget"
    arm.engine.FACTOR_DIRECTION = "high"
    arm.engine.FACTOR_MODE = "raw"
    arm.engine.CANDIDATE_WEIGHT = 0.0
    arm.control_engine.CANDIDATE_VARIANT = BASE
    arm.control_engine.SCORE_FIELD = BASE
    return arm


def run_rows() -> list[dict[str, str]]:
    return [
        {"variant": variant, "window": window, "cost": cost, "phase": phase}
        for variant in VARIANTS
        for window, cost, phase in WINDOW_COST_ROWS
    ]


def _run_window(arm: Any, window: str, cost: str, label: str) -> dict[str, Any]:
    start, end = baseline.r710.runtime.OUTER_WINDOWS[window] if window in baseline.r710.runtime.OUTER_WINDOWS else (
        next(fold["start"] for fold in baseline.r654._folds() if fold["id"] == window),
        next(fold["end"] for fold in baseline.r654._folds() if fold["id"] == window),
    )
    return arm.engine._r578()._run_window(
        arm.engine._r578().runtime_fixed,
        arm.engine._r578().service,
        arm.engine._r578().prepared_by_window[window],
        score_field=arm.engine.SCORE_FIELD,
        sizing="equal",
        start=start,
        end=end,
        cost_label=cost,
        label=label,
    )


def formal_runs(loaded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    benchmark = baseline.r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    arm = _module()
    output = {}
    for row in run_rows():
        max_positions, industry_cap = (10, 3) if row["variant"] == BASE else (8, 2)
        if row["window"] in baseline.r710.runtime.OUTER_WINDOWS:
            start, end = baseline.r710.runtime.OUTER_WINDOWS[row["window"]]
        else:
            fold = next(item for item in baseline.r654._folds() if item["id"] == row["window"])
            start, end = fold["start"], fold["end"]
        old_positions, old_cap = r578.MAX_POSITIONS, r578.INDUSTRY_CAP
        try:
            r578.MAX_POSITIONS, r578.INDUSTRY_CAP = max_positions, industry_cap
            raw = r578._run_window(
                loaded["runtime_fixed"],
                loaded["service"],
                loaded["prepared_by_window"][row["window"]],
                score_field=arm.engine.SCORE_FIELD,
                sizing="equal",
                start=start,
                end=end,
                cost_label=row["cost"],
                label=f"r773_{row['variant']}_{row['window']}_{row['cost']}",
            )
        finally:
            r578.MAX_POSITIONS, r578.INDUSTRY_CAP = old_positions, old_cap
        profile = baseline.r708.aligned_profile(raw, loaded["hs300"])
        formal = raw.get("formal_evidence") or {}
        raw["run_id"] = formal.get("run_id")
        raw["manifest_path"] = formal.get("manifest_path")
        raw["manifest_sha256"] = formal.get("manifest_sha256")
        raw["profile"] = profile
        raw["metrics"] = {
            "excess_hs300_annual": profile["annualized_excess"],
            "excess_sharpe": profile["excess_sharpe"],
        }
        raw["stats"].update(
            total_return=profile["total_return"],
            annual_return=profile["annualized_return"],
            max_drawdown=profile["max_drawdown"],
        )
        output[f"{row['variant']}|{row['window']}|{row['cost']}"] = raw
    return output


def analyse(runs: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[tuple[str, bytes]], Any]:
    arm = _module()
    point = arm.engine.aggregate_fold_point(runs)
    selection = arm.adapter.select_candidate_increment(point)
    validation = arm.engine.validation_confirmation(selection, runs)
    adapter = baseline.r708.history._private_adapter()
    adapter.PREFIX, adapter.VARIANTS = PREFIX, VARIANTS
    adapter.engine, adapter.selection_protocol = arm.engine, arm.selection_protocol
    receipt, attachments = adapter._analysis(runs, selection)
    public = []
    for row in run_rows():
        run = runs[f"{row['variant']}|{row['window']}|{row['cost']}"]
        public.append(
            {
                **row,
                **{k: run[k] for k in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence", "profile")},
                "curve_sha256": baseline.r710.runtime.canonical_sha256(run["curve"]),
                "trades_sha256": baseline.r710.runtime.canonical_sha256(run["trades"]),
            }
        )
    return {"selection": selection, "validation_confirmation": validation, "standard_validation": receipt, "runs": public}, attachments, arm


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R773A R769 评分下的 p8/c2 执行集中度",
        "",
        "R769 K7+R711 评分不变，仅把执行预算从 p10/c3 收紧到 p8/c2。",
        "",
        f"训练平均年化超额差 {point['mean_incremental_excess_annual']:+.4%}，复合收益差 {point['compounded_incremental_return']:+.4%}。",
        "",
        "|组合|窗口|成本|年化收益|年化超额|最大回撤|Sharpe|Sortino|Calmar|盈亏比|利润因子|胜率|",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in metrics["runs"]:
        profile = row["profile"]

        def fmt(key: str, percent: bool = False, profile=profile) -> str:
            value = profile.get(key)
            if value is None:
                return "unknown"
            return f"{value:.2%}" if percent else f"{value:.2f}"

        lines.append(
            f"|{row['variant']}|{row['window']}|{row['cost']}|"
            f"{fmt('annualized_return', True)}|{fmt('annualized_excess', True)}|"
            f"{fmt('max_drawdown', True)}|{fmt('sharpe')}|{fmt('sortino')}|"
            f"{fmt('calmar')}|{fmt('avg_win_loss_ratio')}|"
            f"{fmt('profit_factor')}|{fmt('win_rate', True)}|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines) + "\n"


def _study(module: Any, loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    runs = formal_runs(loaded)
    metrics, attachments, _arm = analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 24,
            "active_version": None,
            "selected_variant": selection["selected_variant"],
            "validation_confirmed": validation["validation_confirmed"],
        },
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=[
            "p8/c2 不能补偿更高集中度风险时保留为负知识，不扩展执行参数网格。"
        ],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=module.PREREG,
        result=result,
        markdown=_report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def preregistration_payload(module: Any, loaded: dict[str, Any], diagnostics: dict[str, Any], original_payload: Any) -> dict[str, Any]:
    del original_payload
    r714_hash = baseline.r710.runtime.verify_sidecar(
        baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
    )
    r769_hash = baseline.r710.runtime.verify_sidecar(
        ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_result.json"
    )
    plan = baseline._verified_template()
    plan.update(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=baseline.sha256(ROOT / RUNNER),
        input_hashes={
            **baseline._data_hashes(),
            **baseline._code_hashes(),
            "r773a_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r773a_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r773a_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r769_result_sha256": r769_hash,
            "r714_preregistration_sha256": baseline.r710.runtime.verify_sidecar(baseline.PREREG),
            "r714_result_sha256": r714_hash,
        },
        question="R769 的 K7+R711 评分在 p8/c2 更高集中度下，能否提高成本后收益且风险可补偿？",
        hypothesis="若评分有效，收紧仓位和行业上限会集中在更高分股票上，可能提高收益但加深回撤；训练两项增量必须同时为正。",
        parameters={
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {"r714_result": r714_hash, "r769_result": r769_hash},
            "control_variant": BASE,
            "candidate_binding": {
                "variant": CANDIDATE,
                "base": BASE,
                "score": "R769 K7+R711 corrected",
                "formula": "score unchanged; execution budget only",
            },
            "windows": baseline.r710.runtime.ALL_WINDOWS,
            "run_budget": {"new": 24, "reuse": 0, "runs": run_rows()},
            "execution_grid": {
                "base": {"max_positions": 10, "industry_cap": 3},
                "candidate": {"max_positions": 8, "industry_cap": 2},
            },
            "execution_config_sha256": {
                "base": baseline.canonical_sha256({"max_positions": 10, "industry_cap": 3}),
                "candidate": baseline.canonical_sha256({"max_positions": 8, "industry_cap": 2}),
            },
            "score_diagnostics": diagnostics,
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
            "prepared_matrix_binding": {"windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"]},
            "runtime_code_binding": loaded["current_runtime_binding"],
            "selection_protocol": _module().selection_protocol(),
            "standard_validation": _module().adapter.VALIDATION,
            "bootstrap": baseline._verified_template()["parameters"]["bootstrap"],
        },
        gates={
            "known_limits": LIMITS,
            "selection": _module().selection_protocol(),
            "formal_chain": {"new_runs": 24, "reuse": 0},
            "active_version": None,
        },
        falsification_checks=[
            "训练三折平均年化超额差和复合收益差必须同时严格为正才入选。",
            "只有相对 R769 p10/c3 的正式成本后路径证据有效；p8/c2 未入选或验证未确认均保留为负知识。",
            "只测试一个预注册执行预算，不扩展 p9/p7、cap1 或止损/持有期网格。",
            "不因单月亏损、单折落后或单窗回撤增加机械淘汰条件。",
        ],
        output_policy=baseline.r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")

def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module._module = _module
    module.build_scores = lambda: r769.build_scores()
    module.formal_runs = formal_runs
    module.analyse = analyse
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(module, loaded, diagnostics, original_payload)
    module.study = lambda loaded, diagnostics, frozen, digest: _study(module, loaded, diagnostics, frozen, digest)
    module.report = _report
    module.main(argv)


if __name__ == "__main__":
    main()
