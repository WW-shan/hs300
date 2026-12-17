#!/usr/bin/env python3
"""R768 adds R711 holder retention as a fixed risk complement to corrected K6."""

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
import research_r711_holder_retention as r711  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R768"
PREFIX = "r768_k6_r711_risk_complement"
RUNNER = "scripts/research_r768_k6_r711_risk_complement.py"
TEST_FILE = "backend/tests/test_research_r768_k6_r711_risk_complement.py"
PLAN = "docs/research-audits/2026-12-17-r768-k6-r711-risk-complement-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
K6_FIELD = r657.SCORE_FIELDS["k6_cq_w0p25"]
FACTOR_ID = "r711_holder_retention_risk_complement"
CANDIDATE = "static13_cq_k6_corrected_r711_w0p05"
DIRECTION = "high"
WEIGHT = 0.05
BASE_UNITS = 13.25
RAW_RANK_FIELD = "_r768_r711_high_rank"
FORMULA = (
    "修正 K6/现金质量 0.25 评分作为 13.25 个因子单位的归一化底座，加入 R711 股东身份留存高向排名 0.05；"
    "R711 缺失时保持 K6 评分。"
)
LIMITS = [
    "固定 R630 的 283 只股票；R711 使用 R87 股东名单重建代理，公告日不能证明供应商原始发布时间。",
    "R711 只配对相邻完整季度；缺名单、季度断档或公告不完整时为空，不跨缺季沿用。",
    "修正 K6 与 R711 都不是独立样本外；K6 的 EP 条件依赖旧训练分折参数，现金质量仍与应计/OCF 同轴。",
    "只测试固定 0.05 因子单位的 R711 风险互补，不扩展权重、状态或参数网格；仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def combine_k6_r711(frame: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {"date", "symbol", K6_FIELD, "raw", CONTROL}
    if missing := required - set(frame.columns):
        raise ValueError(f"R768 frame missing columns: {sorted(missing)}")
    scored = frame.with_columns(
        r715.r652._directional_percentile_expr("raw", DIRECTION)
        .cast(pl.Float64)
        .alias(RAW_RANK_FIELD)
    ).with_columns(
        pl.when(pl.col(K6_FIELD).is_not_null())
        .then(pl.col(K6_FIELD) / 100.0 * BASE_UNITS)
        .otherwise(None)
        .alias("_r768_base_num"),
        pl.when(pl.col(RAW_RANK_FIELD).is_not_null())
        .then(pl.lit(WEIGHT) * pl.col(RAW_RANK_FIELD))
        .otherwise(0.0)
        .alias("_r768_r711_num"),
        pl.when(pl.col(RAW_RANK_FIELD).is_not_null())
        .then(pl.lit(WEIGHT))
        .otherwise(0.0)
        .alias("_r768_r711_den"),
    ).with_columns(
        ((pl.col("_r768_base_num") + pl.col("_r768_r711_num")) / (BASE_UNITS + pl.col("_r768_r711_den")) * 100.0)
        .alias(CANDIDATE)
    )
    missing = scored.filter(pl.col(RAW_RANK_FIELD).is_null())
    if missing.height:
        diff = float(
            missing.select((pl.col(CANDIDATE) - pl.col(K6_FIELD)).abs().max()).item() or 0.0
        )
        if diff > 1e-10:
            raise RuntimeError(f"R768 missing-R711 K6 passthrough mismatch: {diff}")
    diagnostics = {
        "rows": scored.height,
        "r711_valid_rows": scored.filter(pl.col(RAW_RANK_FIELD).is_not_null()).height,
        "r711_coverage": float(scored.select(pl.col(RAW_RANK_FIELD).is_not_null().mean()).item()),
        "k6_coverage": float(scored.select(pl.col(K6_FIELD).is_not_null().mean()).item()),
        "base_units": BASE_UNITS,
        "weight": WEIGHT,
    }
    return scored, diagnostics



def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r768_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R768 cannot load R717 base")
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
        m.engine.CANDIDATE_WEIGHT = WEIGHT
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    dates = sorted(panel["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    holder, holder_diag = r711.raw_factor(dates, symbols)
    frame = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(holder, on=["date", "symbol"], how="left", validate="1:1")
    scored, combo_diag = combine_k6_r711(frame)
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
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window = scored.filter(pl.col("date").is_between(start, end))
    window_coverage = float(
        window.select(pl.col(RAW_RANK_FIELD).is_not_null().mean()).item() or 0.0
    )
    diagnostics.update(
        {
            "holder_source": holder_diag,
            "k6_r711_combo": {**combo_diag, "window_r711_coverage": window_coverage},
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "factor_coverage_full": window_coverage,
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R768 K6 + R711 风险互补",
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
            "K6 + R711 风险互补未提供稳定增量时保留为历史负知识，不继续调权或扩展组合网格。"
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
            "r768_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r768_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r768_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r768_holder_source_sha256": diagnostics["holder_source"]["source_sha256"],
            "r768_holder_manifest_sha256": diagnostics["holder_source"]["manifest_sha256"],
        }
    )
    result["question"] = (
        "在修正 K6 高收益评分上加入 R711 股东留存 0.05 风险互补，能否在保留大部分收益的同时收窄回撤？"
    )
    result["hypothesis"] = (
        "R711 在 R714 上曾收窄回撤；把它以固定 0.05 因子单位加入修正 K6，"
        "若训练增量与全期风险补偿同时改善，则保留为高收益进攻/风险互补候选；否则保留负知识。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": WEIGHT,
        "base_units": BASE_UNITS,
        "formula": FORMULA,
    }
    result["falsification_checks"] = [
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选；缺失不转成零或正。",
        "只有相对 R714 的正式成本后路径证据有效；未入选或验证未确认均保留为负知识。",
        "R711 缺失时保持 K6 评分，不填零；只配对相邻完整季度，不跨缺季沿用。",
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
