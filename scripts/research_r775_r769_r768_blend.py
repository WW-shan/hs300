#!/usr/bin/env python3
"""R775 blends the frozen R769 and R768 scores 50/50 against R714."""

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
import research_r768_k6_r711_risk_complement as r768  # noqa: E402
import research_r769_k7_r711_risk_complement as r769  # noqa: E402

RESEARCH_ID = "R775"
PREFIX = "r775_r769_r768_blend"
RUNNER = "scripts/research_r775_r769_r768_blend.py"
TEST_FILE = "backend/tests/test_research_r775_r769_r768_blend.py"
PLAN = "docs/research-audits/2026-12-17-r775-r769-r768-blend-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "r769_r768_equal_blend"
CANDIDATE = "static13_cq_r769_r768_equal_blend"
DIRECTION = "high"
WEIGHT = 1.0
RAW_RANK_FIELD = "_r775_blend_high_rank"
R769_FIELD = r769.CANDIDATE
R768_FIELD = r768.CANDIDATE
FORMULA = "R769 与 R768 的 0–100 评分按 50/50 等权混合；单端可用时使用可用端，两端缺失保持 null。"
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
    m = r769._base_module()
    m._module = r769._module_high(m)
    arm = m._module()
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
    arm.engine.VARIANTS = (CONTROL, CANDIDATE)
    arm.control_engine.CANDIDATE_VARIANT = arm.control_engine.SCORE_FIELD = CONTROL
    return arm


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    loaded769, diag769 = r769.build_scores()
    loaded768, diag768 = r768.build_scores()
    diagnostics: dict[str, Any] = {}
    if loaded769["panel"].select("date", "symbol").sort(["date", "symbol"]).equals(
        loaded768["panel"].select("date", "symbol").sort(["date", "symbol"])
    ) is False:
        raise ValueError("R775 source panels do not share the same axis")
    frame = loaded769["panel"].select("date", "symbol", CONTROL, R769_FIELD).join(
        loaded768["panel"].select("date", "symbol", R768_FIELD),
        on=["date", "symbol"],
        how="inner",
        validate="1:1",
    )
    scored, blend_diag = blend_scores(frame)
    score_frame = scored.select("date", "symbol", CONTROL, CANDIDATE).sort(["date", "symbol"])
    loaded = dict(loaded769)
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
    window_coverage = float(window.select(pl.col(CANDIDATE).is_not_null().mean()).item() or 0.0)
    diagnostics.update(
        {
            "r769_source": diag769,
            "r768_source": diag768,
            "blend": {**blend_diag, "window_coverage": window_coverage},
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "factor_coverage_full": window_coverage,
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R775 R769 + R768 50/50 等权混合",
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
            "R769/R768 混合未提供优于单腿前沿的收益—风险折中时保留为历史负知识，不扩展混合权重网格。"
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
    result = original_payload(loaded, diagnostics)
    for key in ("r717_runner_sha256", "r717_test_sha256", "r717_plan_sha256", "income_part_sha256", "industry_history_sha256"):
        result["input_hashes"].pop(key, None)
    result["input_hashes"].update({
        "r775_runner_sha256": baseline.sha256(ROOT / RUNNER),
        "r775_test_sha256": baseline.sha256(ROOT / TEST_FILE),
        "r775_plan_sha256": baseline.sha256(ROOT / PLAN),
        "r769_result_sha256": baseline.r710.runtime.verify_sidecar(ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_result.json"),
        "r768_result_sha256": baseline.r710.runtime.verify_sidecar(ROOT / "data/factor_research/research/r768_k6_r711_risk_complement_result.json"),
    })
    result["question"] = "R769 与 R768 的 50/50 等权评分混合，能否优于两者的单腿前沿？"
    result["hypothesis"] = "R769 偏高收益、R768 偏回撤，等权混合可能得到中间风险收益点；若不能优于单腿或验证未确认，则保留负知识。"
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": 1.0,
        "formula": FORMULA,
    }
    result["parameters"]["source_results"]["r769_result"] = baseline.r710.runtime.verify_sidecar(ROOT / "data/factor_research/research/r769_k7_r711_risk_complement_result.json")
    result["parameters"]["source_results"]["r768_result"] = baseline.r710.runtime.verify_sidecar(ROOT / "data/factor_research/research/r768_k6_r711_risk_complement_result.json")
    result["falsification_checks"] = [
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选。",
        "只有相对 R714 的正式成本后路径证据有效；未入选或验证未确认均保留为负知识。",
        "只测试固定 50/50 等权混合，不扩展 60/40、40/60 或其他权重网格。",
        "不因单月亏损、单折落后或单窗回撤增加机械淘汰条件。",
    ]
    result["gates"]["known_limits"] = LIMITS
    return result


def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module._module = _module
    module.build_scores = build_scores
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(module, loaded, diagnostics, original_payload)
    module.study = lambda loaded, diagnostics, frozen, digest: _study(module, loaded, diagnostics, frozen, digest)
    module.report = _report
    module.main(argv)


if __name__ == "__main__":
    main()
