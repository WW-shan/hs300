#!/usr/bin/env python3
"""R757 tests a fixed risk-complement combination of R711 and F6."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R757"
PREFIX = "r757_combo_r711_f6"
RUNNER = "scripts/research_r757_combo_r711_f6.py"
TEST_FILE = "backend/tests/test_research_r757_combo_r711_f6.py"
PLAN = "docs/research-audits/2026-12-17-r757-combo-r711-f6-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "combo_r711_f6_holder_industry"
CANDIDATE = "static13_cq_combo_r711_f6_w0p15"
DIRECTION = "high"
WEIGHT = 0.15
RAW_RANK_FIELD = "_r757_combo_high_rank"
FORMULA = (
    "R711 股东身份留存率高向排名与 F6 行业相对领涨、个股相对弱势高向排名每日等权平均，"
    "固定总候选权重 0.15，任一端缺失保持 R714 对照分。"
)
LIMITS = [
    "固定 R630 的 283 只股票；R711 使用本地 R87 股东名单重建代理，F6 使用本地行业动量与个股相对行业动量。",
    "R711 只配对相邻完整季度，F6 依赖行业和个股价格历史；任一缺失保持 null，不填零、不跨季回填。",
    "只测试固定等权组合和 0.15 总权重，不扩展方向、权重、状态、行业或参数网格。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r757_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R757 cannot load R717 base")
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


def f6_panel(dates: list[date], symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    from app.factor_research.extended_parameter_data import load_existing_ext_factors

    fields = {"industry_mom_20d": "industry_mom_20d", "stock_rel_industry_20d": "stock_rel_industry_20d"}
    factors = load_existing_ext_factors(ROOT / "data", fields)
    frame = factors.filter(
        pl.col("symbol").cast(pl.String).is_in(symbols)
        & pl.col("date").cast(pl.Date).is_in(dates)
    ).with_columns(
        pl.col("date").cast(pl.Date),
        pl.col("symbol").cast(pl.String),
        pl.col("industry_mom_20d").cast(pl.Float64),
        pl.col("stock_rel_industry_20d").cast(pl.Float64),
    ).sort(["date", "symbol"])
    if frame.height != len(dates) * len(symbols):
        raise ValueError("F6 ext-factor panel does not cover the frozen signal grid")
    scored = frame.with_columns(
        pl.col("industry_mom_20d").rank("average").over("date").alias("_industry_rank"),
        pl.col("stock_rel_industry_20d").rank("average").over("date").alias("_stock_rank"),
        pl.col("industry_mom_20d").count().over("date").alias("_industry_count"),
        pl.col("stock_rel_industry_20d").count().over("date").alias("_stock_count"),
    ).with_columns(
        pl.when(
            pl.col("industry_mom_20d").is_not_null() & pl.col("stock_rel_industry_20d").is_not_null()
        )
        .then(
            (
                pl.when(pl.col("industry_mom_20d").is_not_null())
                .then((pl.col("_industry_rank") - 1.0) / pl.max_horizontal(pl.lit(1.0), pl.col("_industry_count") - 1.0))
                .otherwise(None)
                + pl.when(pl.col("stock_rel_industry_20d").is_not_null())
                .then((pl.col("_stock_rank") - 1.0) / pl.max_horizontal(pl.lit(1.0), pl.col("_stock_count") - 1.0))
                .otherwise(None)
            )
            / 2.0
        )
        .otherwise(None)
        .alias(FACTOR_ID)
    )
    valid = scored.filter(pl.col(FACTOR_ID).is_not_null()).height
    return scored.select("date", "symbol", FACTOR_ID), {
        "rows": scored.height,
        "valid_rows": valid,
        "missing_rows": scored.height - valid,
        "coverage": valid / scored.height if scored.height else None,
    }


def combine_r711_f6(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(
        pl.col("raw").rank("average").over("date").alias("_r711_rank"),
        pl.col(FACTOR_ID).rank("average").over("date").alias("_f6_rank"),
        pl.col("raw").count().over("date").alias("_r711_count"),
        pl.col(FACTOR_ID).count().over("date").alias("_f6_count"),
    ).with_columns(
        pl.when(pl.col("raw").is_not_null())
        .then((pl.col("_r711_rank") - 1.0) / pl.max_horizontal(pl.lit(1.0), pl.col("_r711_count") - 1.0))
        .otherwise(None)
        .alias("_r711_percentile"),
        pl.when(pl.col(FACTOR_ID).is_not_null())
        .then((pl.col("_f6_rank") - 1.0) / pl.max_horizontal(pl.lit(1.0), pl.col("_f6_count") - 1.0))
        .otherwise(None)
        .alias("_f6_percentile"),
    ).with_columns(
        pl.when(pl.col("raw").is_not_null() & pl.col(FACTOR_ID).is_not_null())
        .then((pl.col("_r711_percentile") + pl.col("_f6_percentile")) / 2.0)
        .otherwise(None)
        .alias("combo_raw")
    )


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
    import research_r711_holder_retention as r711

    panel, base_scores, diagnostics = r715._base_frame()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(pl.col("date").is_between(start, end)).select("date", "symbol").sort(["symbol", "date"])
    dates = sorted(grid["date"].unique().to_list())
    symbols = sorted(grid["symbol"].unique().to_list())
    f6, f6_diag = f6_panel(dates, symbols)
    holder, holder_diag = r711.raw_factor(dates, symbols)
    panel = panel.join(base_scores.select("date", "symbol", CONTROL), on=["date", "symbol"], how="left", validate="1:1").join(f6, on=["date", "symbol"], how="left", validate="1:1").join(holder, on=["date", "symbol"], how="left", validate="1:1")
    panel = combine_r711_f6(panel)
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r757_base_num"),
        base_den.alias("_r757_base_den"),
        (base_num / base_den * 100.0).alias("_r757_base_check"),
    )
    max_diff = float(check.select((pl.col("_r757_base_check") - pl.col(CONTROL)).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R757 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr("combo_raw", DIRECTION).alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r757_base_num"),
            denominator=pl.col("_r757_base_den"),
            candidate_rank=pl.col(RAW_RANK_FIELD),
            candidate_weight=WEIGHT,
        ).alias(CANDIDATE)
    )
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
    signal_scored = scored.filter(pl.col("date").is_between(start, end))
    diagnostics.update(
        {
            "holder_source": holder_diag,
            "f6_source": f6_diag,
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "signal_window_start": str(start),
            "signal_window_end": str(end),
            "full_grid_rows": len(dates) * len(symbols),
            "valid_rows": f6_diag["valid_rows"],
            "factor_coverage_full": f6_diag["coverage"],
            "score_panel_rows": signal_scored.height,
            "score_panel_coverage": f6_diag["coverage"],
            "valid_days": f6_diag["valid_rows"],
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    validation = metrics["validation_confirmation"]
    lines = [
        "# R757 R711 与 F6 风险互补组合",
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
            "R711 与 F6 风险互补未提供稳定增量时保留为历史负知识，不继续调权或扩展组合网格。"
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
            "r757_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r757_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r757_plan_sha256": baseline.sha256(ROOT / PLAN),
        }
    )
    result["question"] = (
        "R711 股东留存与 F6 行业相对领涨、个股相对弱势的固定等权组合，"
        "能否在 R714 当前对照上提高成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "股东留存提供风险互补，F6 提供行业补涨进攻暴露；"
        "固定等权 0.15 应改善训练折成本后相对收益，证据不足则保留负知识。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": WEIGHT,
        "formula": FORMULA,
    }
    result["falsification_checks"] = [
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选；缺失不转成零或正。",
        "只有相对 R714 的正式成本后路径证据有效；未入选或验证未确认均保留为负知识。",
        "R711 或 F6 任一端缺失时保持 null，不填零、不反向回选、不扩展权重网格。",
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
