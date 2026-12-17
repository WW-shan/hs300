#!/usr/bin/env python3
"""R759 tests the built-in vol-target position policy on the R714 control."""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R759"
PREFIX = "r759_vol_target_policy"
RUNNER = "scripts/research_r759_vol_target_policy.py"
TEST_FILE = "backend/tests/test_research_r759_vol_target_policy.py"
PLAN = "docs/research-audits/2026-12-17-r759-vol-target-policy-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_v2_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
CANDIDATE = "static13_cq_vol_target_policy"
FACTOR_ID = "vol_target_policy"
DIRECTION = "high"
WEIGHT = 1.0
POLICY_ID = "up_vol_target_14"
POLICY_PARAMS = {"target": 0.14, "lookback": 60, "floor": 0.50}
FORMULA = (
    "候选分数与 R714 完全相同，唯一差异是执行层使用 up_vol_target_14："
    "60日组合波动目标14%、最低预算50%，只缩不放；对照臂保持等权满预算。"
)
LIMITS = [
    "固定 R630 的 283 只股票和执行参数；候选与对照的评分完全相同，只改变执行层仓位预算。",
    "使用内置 up_vol_target_14，参数固定为 target=0.14、lookback=60、floor=0.50，不做参数网格。",
    "vol target 只缩买入预算，不放大杠杆、不做空；已有持仓路径仍受原止损、持有期和行业上限约束。",
    "仅做本地历史诊断，不联网、不做定时任务、不激活组合、不生成订单。",
]


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r759_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R759 cannot load R717 base")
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
    module.RAW_RANK_FIELD = "_r759_policy_rank"
    module.LIMITS = LIMITS
    return module


def policy_config(config: Any) -> Any:
    """Apply the fixed built-in policy to the candidate-only config."""
    config.position_sizing = "policy"
    config.position_policy = POLICY_ID
    config.position_policy_params = dict(POLICY_PARAMS)
    config.max_exposure_pct = 1.0
    return config


def configured_exposure(config: Any) -> Any:
    return config.get("max_exposure_pct") if isinstance(config, dict) else config.max_exposure_pct


def policy_config_checks(checks: dict[str, bool], config: Any) -> dict[str, bool]:
    """Replace the private adapter's no-policy gate with exact policy binding."""
    output = dict(checks)
    exact = (
        config.position_sizing == "policy"
        and config.position_policy == POLICY_ID
        and config.position_policy_params == POLICY_PARAMS
        and config.max_exposure_pct == 1.0
    )
    output.pop("position_sizing", None)
    output.pop("no_policy", None)
    output["policy_binding"] = exact
    return output


def _module_high(module: Any):
    original = module._module

    def build():
        m = original()
        m.engine.FACTOR_ID = FACTOR_ID
        m.engine.FACTOR_DIRECTION = DIRECTION
        m.engine.RAW_RANK_FIELD = "_r759_policy_rank"
        m.engine.SCORE_FIELD = CANDIDATE
        m.engine.BASELINE_SCORE_FIELD = CONTROL
        m.engine.CANDIDATE_WEIGHT = WEIGHT
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        original_execution = m.execution
        engine_module = m.engine
        original_checks = engine_module._config_checks
        original_manifest_checks = engine_module._manifest_checks

        def config_checks(config, prepared, window, cost, service):
            checks = original_checks(config, prepared, window, cost, service)
            if config.position_sizing == "equal" and config.position_policy is None:
                return checks
            return policy_config_checks(checks, config)

        def manifest_checks(manifest, window, cost):
            config = manifest.get("config") or {}
            checks = dict(original_manifest_checks(manifest, window, cost))
            if config.get("position_sizing") == "equal" and config.get("position_policy") is None:
                return checks
            exact = (
                config.get("position_sizing") == "policy"
                and config.get("position_policy") == POLICY_ID
                and config.get("position_policy_params") == POLICY_PARAMS
                and configured_exposure(config) == 1.0
            )
            checks.pop("position_sizing", None)
            checks.pop("no_policy", None)
            checks["policy_binding"] = exact
            return checks

        engine_module._config_checks = config_checks
        engine_module._manifest_checks = manifest_checks

        def execution(loaded, row):
            arm, binding = original_execution(loaded, row)
            if row["variant"] == CANDIDATE:
                policy_config(binding["config"])
            return arm, binding

        m.execution = execution
        return m

    return build


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    panel = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    scored = panel.with_columns(pl.col(CONTROL).alias(CANDIDATE))
    score_frame = scored.select("date", "symbol", CONTROL, CANDIDATE).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [CANDIDATE])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            CANDIDATE: baseline.r630.array_digest(item.market_data.fields[CANDIDATE]),
        }
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = (
        prepared,
        bindings,
        score_frame,
    )
    diagnostics.update(
        {
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": 0.0,
            "factor_coverage_full": 1.0,
            "policy_id": POLICY_ID,
            "policy_params": POLICY_PARAMS,
            "candidate_score_equals_control": bool(
                scored.select((pl.col(CONTROL) - pl.col(CANDIDATE)).abs().max()).item() == 0.0
            ),
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    validation = metrics["validation_confirmation"]
    lines = [
        "# R759 内置波动目标仓位策略",
        "",
        FORMULA,
        "",
        f"训练平均年化超额差 {point['mean_incremental_excess_annual']:+.4%}，"
        f"复合收益差 {point['compounded_incremental_return']:+.4%}；"
        f"训练资格：`{point.get('selection_eligible', validation.get('selected_variant') is not None)}`；"
        f"验证状态：`{validation['status']}`。",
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
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in LIMITS)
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
            "内置波动目标仓位策略未提供稳定增量时保留为历史负知识，不调目标、回看或 floor 网格。"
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


def preregistration_payload(
    module: Any,
    loaded: dict[str, Any],
    diagnostics: dict[str, Any],
    original_payload: Any,
) -> dict[str, Any]:
    result = original_payload(loaded, diagnostics)
    for key in (
        "r717_runner_sha256",
        "r717_test_sha256",
        "r717_plan_sha256",
        "income_part_sha256",
        "industry_history_sha256",
    ):
        result["input_hashes"].pop(key, None)
    result["input_hashes"].update(
        {
            "r759_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r759_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r759_plan_sha256": baseline.sha256(ROOT / PLAN),
        }
    )
    result["question"] = (
        "内置 up_vol_target_14 仓位策略能否在评分与 R714 完全相同的情况下，通过仅缩放买入预算改善成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "降低高波动时期的买入预算可能改善回撤和复利；固定目标 14%、60日回看、50%下限检验其相对 R714 等权对照的增量。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": WEIGHT,
        "formula": FORMULA,
        "position_policy": POLICY_ID,
        "position_policy_params": POLICY_PARAMS,
    }
    result["falsification_checks"] = [
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选；缺失不转成零或正。",
        "只有相对 R714 的正式成本后路径证据有效；未入选或验证未确认均保留为负知识。",
        "候选与对照评分必须逐值一致，只允许执行层仓位预算不同。",
        "不因单月亏损、单折落后、单窗回撤或 IC 未达标增加机械淘汰条件。",
    ]
    result["gates"]["known_limits"] = LIMITS
    return result


def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module._module = _module_high(module)
    module.build_scores = build_scores
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(
        module, loaded, diagnostics, original_payload
    )
    module.study = lambda loaded, diagnostics, frozen, digest: _study(
        module, loaded, diagnostics, frozen, digest
    )
    module.report = _report
    module.main(argv)


if __name__ == "__main__":
    main()
