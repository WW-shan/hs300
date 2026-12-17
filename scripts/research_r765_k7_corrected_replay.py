#!/usr/bin/env python3
"""R765 replays old K7/cash-quality 0.25 under the corrected financial data."""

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

import research_r657a_k6_cash_quality as r657  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R765"
PREFIX = "r765_k7_corrected_replay"
RUNNER = "scripts/research_r765_k7_corrected_replay.py"
TEST_FILE = "backend/tests/test_research_r765_k7_corrected_replay.py"
PLAN = "docs/research-audits/2026-12-17-r765-k7-corrected-replay-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
SOURCE_FIELD = r657.SCORE_FIELDS["k7_cq_w0p25"]
FACTOR_ID = "k7_cq_w0p25_corrected"
CANDIDATE = "r765_k7_cq_w0p25_corrected"
DIRECTION = "high"
RAW_RANK_FIELD = "_r765_k7_score"
FORMULA = (
    "旧 K7/w1.5 + 现金质量残差 0.25 结构，在 R714 修复后的共享财务模块与 R715 面板上重新物化；"
    "EP 在 n_active>=7 时权重 1.5，fallback 为 0，不改变其他参数。"
)
LIMITS = [
    "固定 R630 的 283 只股票；修正后的 K7 不是独立样本外，验证期已被历史研究反复使用。",
    "K7 的 EP 条件依赖训练分折选出的参数；旧 R659A/R657A 的 22.17% 结果只作历史参照，不能直接替代修正后路径。",
    "现金质量仍与应计/OCF 同轴；本轮只重放旧 K7 结构，不追加权重、状态或参数网格。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r765_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R765 cannot load R717 base")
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


def _module_high(module: Any):
    original = module._module

    def build():
        m = original()
        m.engine.FACTOR_ID = FACTOR_ID
        m.engine.FACTOR_DIRECTION = DIRECTION
        m.engine.RAW_RANK_FIELD = RAW_RANK_FIELD
        m.engine.SCORE_FIELD = CANDIDATE
        m.engine.BASELINE_SCORE_FIELD = CONTROL
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def k7_score_frame(panel: pl.DataFrame, base_scores: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {"date", "symbol", CONTROL, SOURCE_FIELD}
    if missing := required - set(panel.columns) - set(base_scores.columns):
        raise ValueError(f"R765 score panel missing columns: {sorted(missing)}")
    if CONTROL not in base_scores.columns:
        raise ValueError(f"R765 baseline missing field: {CONTROL}")
    frame = (
        panel.select("date", "symbol", SOURCE_FIELD)
        .join(
            base_scores.select("date", "symbol", CONTROL),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .with_columns(pl.col(SOURCE_FIELD).cast(pl.Float64).alias(CANDIDATE))
        .sort(["date", "symbol"])
    )
    if frame.select(pl.col(CANDIDATE).is_null().any()).item():
        raise ValueError("R765 corrected K7 score contains nulls")
    diagnostics = {
        "source_field": SOURCE_FIELD,
        "coverage": float(frame.select(pl.col(CANDIDATE).is_not_null().mean()).item()),
        "rows": frame.height,
        "dates": frame["date"].n_unique(),
        "symbols": frame["symbol"].n_unique(),
        "candidate_min": float(frame.select(pl.col(CANDIDATE).min()).item()),
        "candidate_max": float(frame.select(pl.col(CANDIDATE).max()).item()),
    }
    return frame, diagnostics


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    score_frame, score_diagnostics = k7_score_frame(panel, base_scores)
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
            "k7_corrected": score_diagnostics,
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "factor_coverage_full": score_diagnostics["coverage"],
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R765 K7 修正财务同条件重放",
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
            "修正后的 K7 若不能提供高于 R714 对照的收益或风险补偿，则关闭 K7 高收益进攻线，不追加权重或状态网格。"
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
            "r765_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r765_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r765_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r765_source_field": SOURCE_FIELD,
        }
    )
    result["question"] = (
        "旧 K7/w1.5 + cash-quality 0.25 结构在 R714 修正财务口径后，是否仍能提供高于 static13_cq 对照的收益或风险补偿？"
    )
    result["hypothesis"] = (
        "旧 K7 全期 22.17% 的高收益可能部分来自已修复的财务口径误差；用修正后的共享财务模块重放同一 K7 结构，"
        "若训练增量与全期收益仍优于 R714 对照，则保留为高收益进攻候选；否则关闭 K7 线。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "formula": FORMULA,
        "source_field": SOURCE_FIELD,
    }
    result["falsification_checks"] = [
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选；缺失不转成零或正。",
        "只有相对 R714 的正式成本后路径证据有效；未入选或验证未确认均保留为负知识。",
        "K7 的 EP 权重、K 值、现金质量权重、执行参数和窗口全部固定，不扩展权重或状态网格。",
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
