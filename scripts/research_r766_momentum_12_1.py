#!/usr/bin/env python3
"""R766 tests classic 12-1 momentum on the R714 control."""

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

RESEARCH_ID = "R766"
PREFIX = "r766_momentum_12_1"
RUNNER = "scripts/research_r766_momentum_12_1.py"
TEST_FILE = "backend/tests/test_research_r766_momentum_12_1.py"
PLAN = "docs/research-audits/2026-12-17-r766-momentum-12-1-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "momentum_12_1"
CANDIDATE = "static13_cq_momentum_12_1_high_w0p05"
DIRECTION = "high"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r766_momentum_12_1_high_rank"
FORMULA = (
    "12-1动量：close[t-21]/close[t-252]-1，过去约12个月形成期、跳过最近约1个月；高向0.05。"
)
LIMITS = [
    "固定 R630 的 283 只股票；价格来自 R714 冻结复权收盘价，存在幸存者偏差。",
    "任一价格缺失或历史长度不足时因子为 null，保持对照分，不填零。",
    "12-1动量是价格因子，可能受行业和风格暴露影响；与现有趋势/反转因子存在相关性，不能声称完全独立。",
    "只测试固定高向0.05，不扩展窗口、方向、权重、状态或参数网格；仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def momentum_panel(
    prices: pl.DataFrame,
    dates: list[date],
    symbols: list[str],
    *,
    formation: int = 252,
    skip: int = 21,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if formation <= skip or skip < 0:
        raise ValueError("formation must exceed a nonnegative skip")
    frame = (
        prices.filter(pl.col("symbol").is_in(symbols))
        .select("symbol", "date", "close")
        .with_columns(pl.col("close").cast(pl.Float64))
        .sort(["symbol", "date"])
        .with_columns(
            (pl.col("close").shift(skip).over("symbol") / pl.col("close").shift(formation).over("symbol") - 1.0)
            .alias(FACTOR_ID)
        )
        .select("symbol", "date", FACTOR_ID)
    )
    grid = pl.DataFrame(
        {
            "date": [day for day in ordered_dates for _ in symbols],
            "symbol": [symbol for _ in ordered_dates for symbol in symbols],
        },
        schema={"date": pl.Date, "symbol": pl.String},
    )
    frame = grid.join(frame, on=["date", "symbol"], how="left", validate="1:1").sort(["date", "symbol"])
    valid = frame.filter(pl.col(FACTOR_ID).is_not_null())
    per_date = valid.group_by("date").agg(pl.len().alias("n"))
    diagnostics = {
        "signal_rows": frame.height,
        "valid_rows": valid.height,
        "coverage": valid.height / frame.height if frame.height else None,
        "valid_dates": valid["date"].n_unique(),
        "symbols": valid["symbol"].n_unique(),
        "min_cross_section": int(per_date["n"].min()) if per_date.height else None,
        "median_cross_section": float(per_date["n"].median()) if per_date.height else None,
        "formation": formation,
        "skip": skip,
    }
    return frame, diagnostics


def momentum_panel_from_base(
    dates: list[date], symbols: list[str]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    prices = baseline.base()["candidate_panel"]
    return momentum_panel(prices, dates, symbols)


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r766_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R766 cannot load R717 base")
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


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    dates = sorted(panel["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    factor, factor_diag = momentum_panel_from_base(dates, symbols)
    panel = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(factor, on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r766_base_num"),
        base_den.alias("_r766_base_den"),
        (base_num / base_den * 100.0).alias("_r766_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r766_base_check") - pl.col(CONTROL)).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R766 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(FACTOR_ID, DIRECTION).cast(pl.Float64).alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r766_base_num"),
            denominator=pl.col("_r766_base_den"),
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
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window = scored.filter(pl.col("date").is_between(start, end))
    window_coverage = float(
        window.select(pl.col(FACTOR_ID).is_not_null().mean()).item() or 0.0
    )
    diagnostics.update(
        {
            "momentum_12_1": {**factor_diag, "window_coverage": window_coverage},
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": window_coverage,
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R766 12-1 动量高向",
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
            "12-1动量未提供稳定增量时保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。"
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
            "r766_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r766_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r766_plan_sha256": baseline.sha256(ROOT / PLAN),
        }
    )
    result["question"] = (
        "12-1 动量高向能否在 R714 当前对照上提高成本后收益或提供风险补偿？"
    )
    result["hypothesis"] = (
        "过去约12个月形成期、跳过最近约1个月的中期动量，若反映信息扩散和趋势延续，"
        "固定高向0.05应改善训练三折平均年化超额和复合收益；证据不足则保留为负知识。"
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
        "价格缺失或历史长度不足保持 null，不填零、不反向回选、不扩展权重或窗口网格。",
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
