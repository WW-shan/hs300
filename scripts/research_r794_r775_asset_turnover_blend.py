#!/usr/bin/env python3
"""R794 re-runs the R775 + 0.05 asset-turnover blend with explicit control binding."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r675_vwap_bias_reverse as r675  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402
import research_r768_k6_r711_risk_complement as r768  # noqa: E402
import research_r769_k7_r711_risk_complement as r769  # noqa: E402
import research_r775_r769_r768_blend as r775  # noqa: E402
import research_r787_asset_turnover as r787  # noqa: E402

RESEARCH_ID = "R794"
PREFIX = "r794_r775_asset_turnover_blend"
RUNNER = "scripts/research_r794_r775_asset_turnover_blend.py"
TEST_FILE = "backend/tests/test_research_r794_r775_asset_turnover_blend.py"
PLAN = "docs/research-audits/2026-12-18-r794-r775-asset-turnover-blend-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq_r769_r768_equal_blend"
FACTOR_ID = "r794_r775_asset_turnover_blend"
CANDIDATE = "r775_plus_asset_turnover_ttm_high_w0p05"
DIRECTION = "high"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r794_asset_turnover_high_rank"
R769_FIELD = r769.CANDIDATE
R768_FIELD = r768.CANDIDATE
FORMULA = "R775 分数/100 加 0.05×asset_turnover_ttm 高向排名，再除以 1.05×100；asset 缺失保留 R775 分。"
LIMITS = [
    "固定 R630 的 283 只股票；R769/R768 均为训练入选、验证未确认，混合不能视为独立确认。",
    "R769 与 R768 共享 K 核心、现金质量和 R711，混合可能高度相关；不声称完全独立。",
    "只测试固定 50/50 等权混合，不扩展 60/40、40/60 或其他权重网格。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def blend_scores(frame: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {"date", "symbol", R769_FIELD, R768_FIELD}
    if missing := required - set(frame.columns):
        raise ValueError(f"R775 frame missing columns: {sorted(missing)}")
    scored = frame.with_columns(
        pl.when(pl.col(R769_FIELD).is_not_null() & pl.col(R768_FIELD).is_not_null())
        .then((pl.col(R769_FIELD) + pl.col(R768_FIELD)) / 2.0)
        .when(pl.col(R769_FIELD).is_not_null())
        .then(pl.col(R769_FIELD))
        .when(pl.col(R768_FIELD).is_not_null())
        .then(pl.col(R768_FIELD))
        .otherwise(None)
        .alias(CANDIDATE)
    )
    valid = scored.filter(pl.col(CANDIDATE).is_not_null())
    diagnostics = {
        "rows": scored.height,
        "valid_rows": valid.height,
        "coverage": valid.height / scored.height if scored.height else None,
        "both_valid": scored.filter(pl.col(R769_FIELD).is_not_null() & pl.col(R768_FIELD).is_not_null()).height,
        "r769_only": scored.filter(pl.col(R769_FIELD).is_not_null() & pl.col(R768_FIELD).is_null()).height,
        "r768_only": scored.filter(pl.col(R769_FIELD).is_null() & pl.col(R768_FIELD).is_not_null()).height,
    }
    return scored, diagnostics





def asset_blend_score(base_score: pl.Expr, asset_rank: pl.Expr, weight: float = WEIGHT) -> pl.Expr:
    return (
        pl.when(asset_rank.is_not_null())
        .then((base_score / 100.0 + weight * asset_rank) / (1.0 + weight) * 100.0)
        .otherwise(base_score)
    )


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r775_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R775 cannot load R717 base")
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
    module.CONTROL = CONTROL
    module.FACTOR_ID = FACTOR_ID
    module.CANDIDATE = CANDIDATE
    module.FORMULA = FORMULA
    module.RAW_RANK_FIELD = RAW_RANK_FIELD
    module.LIMITS = LIMITS
    return module


def _module():
    arm = r775._module()
    arm.CANDIDATE = CANDIDATE
    arm.CONTROL = CONTROL
    arm.CANDIDATE_VARIANT = CANDIDATE
    arm.CONTROL_VARIANT = CONTROL
    arm.engine.FACTOR_ID = FACTOR_ID
    arm.engine.FACTOR_DIRECTION = DIRECTION
    arm.engine.RAW_RANK_FIELD = RAW_RANK_FIELD
    arm.engine.SCORE_FIELD = CANDIDATE
    arm.engine.BASELINE_SCORE_FIELD = CONTROL
    arm.engine.CANDIDATE_VARIANT = CANDIDATE
    arm.engine.CONTROL_VARIANT = CONTROL
    arm.engine.CANDIDATE_WEIGHT = WEIGHT
    arm.engine.VARIANTS = (CONTROL, CANDIDATE)
    arm.control_engine.CANDIDATE_VARIANT = arm.control_engine.SCORE_FIELD = CONTROL
    return arm


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    loaded, diagnostics = r775.build_scores()
    panel = loaded["panel"]
    factor = r787.load_factor_panel("asset_turnover_ttm")
    frame = panel.join(factor, on=["date", "symbol"], how="left", validate="1:1")
    asset_rank = r715.r652._directional_percentile_expr("asset_turnover_ttm", "high").cast(pl.Float64)
    scored = frame.with_columns(asset_rank.alias(RAW_RANK_FIELD)).with_columns(
        asset_blend_score(pl.col(CONTROL), pl.col(RAW_RANK_FIELD)).alias(CANDIDATE)
    )
    score_frame = scored.select("date", "symbol", CONTROL, CANDIDATE).sort(["date", "symbol"])
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [CANDIDATE])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            CANDIDATE: baseline.r630.array_digest(item.market_data.fields[CANDIDATE]),
        }
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window = scored.filter(pl.col("date").is_between(start, end))
    coverage = float(window.select(pl.col("asset_turnover_ttm").is_not_null().mean()).item() or 0.0)
    diagnostics.update({
        "r775_source": diagnostics.get("blend", {}),
        "asset_turnover": {"factor_id": "asset_turnover_ttm", "coverage_full": coverage, "direction": "high"},
        "baseline_reconstruction_max_abs_diff": 0.0,
        "quarterly_flags": {"not_applicable": True},
        "industry_breadth": {"not_applicable": True},
        "factor_coverage_full": coverage,
    })
    return loaded, diagnostics

def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R794 R775 + 资产周转率低向 0.05 组合",
        "",
        FORMULA,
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
    runs = module.formal_runs(loaded)
    metrics, attachments, _ = module.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=module.RESEARCH_TYPE,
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
            "R775 + 资产周转率 0.05 未提供优于 R775 的收益—风险折中时保留为负知识，关闭资产周转轴，不扩展组合权重网格。"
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
    r714_result = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
    r714_prereg = ROOT / "data/factor_research/research/r714_financial_correction_replay_preregistration.json"
    r630_result = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
    r775_result = ROOT / "data/factor_research/research/r775_r769_r768_blend_result.json"
    r787_result = ROOT / "data/factor_research/research/r787_asset_turnover_ttm_result.json"
    r787_prereg = ROOT / "data/factor_research/research/r787_asset_turnover_ttm_preregistration.json"
    current_members = ROOT / "data/hs300/current_members.json"
    template = baseline._verified_template()
    payload = {
        **template,
        "research_id": RESEARCH_ID,
        "research_type": "diagnostic_simulation",
        "question": "R775 加入资产周转率高向 0.05 后，能否在不显著牺牲收益的情况下提高 Calmar 或降低回撤？",
        "hypothesis": "若资产周转率提供独立风险互补信息，R775+asset 0.05 应相对 R775 改善回撤/Calmar，且收益不应显著恶化；否则关闭资产周转轴。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": baseline.sha256(ROOT / RUNNER),
        "data_source": "local_R714_R630_R775_asset_turnover",
        "input_hashes": {
            **template["input_hashes"],
            "r714_result_sha256": baseline.r710.runtime.verify_sidecar(r714_result),
            "r714_preregistration_sha256": baseline.r710.runtime.verify_sidecar(r714_prereg),
            "r630_result_sha256": baseline.r710.runtime.verify_sidecar(r630_result),
            "r630_selected_symbols_sha256": json.loads(r630_result.read_text())["metrics"]["universe"]["selected_symbols_sha256"],
            "current_members_sha256": baseline.sha256(current_members),
            "r775_result_sha256": baseline.r710.runtime.verify_sidecar(r775_result),
            "r787_result_sha256": baseline.r710.runtime.verify_sidecar(r787_result),
            "r787_preregistration_sha256": baseline.r710.runtime.verify_sidecar(r787_prereg),
            "r794_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r794_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r794_plan_sha256": baseline.sha256(ROOT / PLAN),
            "score_binding_sha256": baseline.r710.runtime.canonical_sha256(loaded["score_binding"]),
        },
        "parameters": {
            "plan": PLAN,
            "candidate_binding": {
                "factor_id": FACTOR_ID,
                "variant": CANDIDATE,
                "direction": DIRECTION,
                "weight": WEIGHT,
                "formula": FORMULA,
            },
            "coverage": diagnostics["factor_coverage_full"],
            "baseline_reconstruction_max_abs_diff": diagnostics["baseline_reconstruction_max_abs_diff"],
            "source_results": {
                "r714_result": baseline.r710.runtime.verify_sidecar(r714_result),
                "r630_result": baseline.r710.runtime.verify_sidecar(r630_result),
                "r775_result": baseline.r710.runtime.verify_sidecar(r775_result),
                "r787_result": baseline.r710.runtime.verify_sidecar(r787_result),
            },
            "standard_validation": {
                "suite_version": "v1",
                "schema_version": 1,
                "status": "not_applicable",
                "reason": "固定组合互补检验，无参数选择。",
                "artifacts": [],
                "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
                "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
            },
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "new_formal_run_count": 24,
            "replay_count": 0,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "训练选择只看 train：相对 R775 的 f1/f2/f3 平均增量年化超额 >0 且三折复合增量收益 >0。",
            "训练入选后只做一次 validation 确认：validation 绝对超额 >0 且候选减 R775 >0，否则记 train_selected_validation_unconfirmed。",
            "full 2x/3x 相对 R775 年化超额均须 >0；若 Calmar < R775 且 2x 超额 <2.0%，记 no_risk_compensation。",
            "失败后关闭资产周转轴与 R775+asset 组合，不测方向、权重、残差、行业中性、窗口或持有期网格。",
            "不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return baseline.r710.prior.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def main(argv: list[str] | None = None) -> None:
    r675.CONTROL_VARIANT = CONTROL
    r675.CANDIDATE_VARIANT = CANDIDATE
    r675.VARIANTS = (CONTROL, CANDIDATE)
    r675.FACTOR_ID = FACTOR_ID
    r675.FACTOR_DIRECTION = DIRECTION
    r675.CANDIDATE_WEIGHT = WEIGHT
    r675.FACTOR_MODE = "raw"
    module = _base_module()
    module._module = _module
    arm = module._module()
    for name in dir(arm.engine):
        fn = getattr(arm.engine, name)
        globals_ = getattr(fn, "__globals__", None)
        if globals_ and "CONTROL_VARIANT" in globals_:
            globals_["CONTROL_VARIANT"] = CONTROL
            globals_["CANDIDATE_VARIANT"] = CANDIDATE
            globals_["VARIANTS"] = (CONTROL, CANDIDATE)
            globals_["FACTOR_ID"] = FACTOR_ID
            globals_["FACTOR_DIRECTION"] = DIRECTION
            globals_["CANDIDATE_WEIGHT"] = WEIGHT
            globals_["FACTOR_MODE"] = "raw"
    module.build_scores = build_scores
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(module, loaded, diagnostics, original_payload)
    module.study = lambda loaded, diagnostics, frozen, digest: _study(module, loaded, diagnostics, frozen, digest)
    module.report = _report
    module.main(argv)


if __name__ == "__main__":
    main()
