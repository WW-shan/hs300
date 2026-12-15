#!/usr/bin/env python3
"""R721 tests A6 industry profit improvement versus price performance divergence."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402
import research_r717_industry_profit_breadth as r717  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r721_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R721 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R721"
    module.PREFIX = "r721_industry_profit_price_divergence"
    module.RUNNER = "scripts/research_r721_industry_profit_price_divergence.py"
    module.PLAN = "docs/research-audits/2026-12-16-r721-industry-profit-price-divergence-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r721_industry_profit_price_divergence_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "a6_industry_profit_price_divergence"
    module.CANDIDATE = "static13_cq_industry_profit_price_divergence_high_w0p05"
    module.FORMULA = "同季同行单季营业利润改善广度（剔除本股）减行业20日价格动量排名，高向 0.05。"
    module.RAW_RANK_FIELD = "_r721_a6_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；行业为 R526 重建时点，不是严格发布 vintage。",
        "A6 将 A1 盈利扩散与行业20日价格动量结合；A1 未入选，二者共享行业分组，不能视为独立样本。",
        "只测试高向 0.05 的基本面与价格背离方向，不扩展低向、权重、状态或参数网格。",
        "只做本地历史诊断，不激活组合、不产生订单或定时任务。",
    ]
    return module


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    symbols = sorted(panel["symbol"].unique().to_list())
    flags, flag_diag = r717.quarterly_flags(symbols)
    factor, factor_diag = r717.industry_breadth(flags)
    from app.factor_research.extended_parameter_data import load_existing_ext_factors

    industry = load_existing_ext_factors(
        ROOT / "data", {"industry_mom_20d": "industry_mom_20d"}
    )
    panel = (
        panel.join(
            base_scores.select("date", "symbol", "static13_cq"),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .join(
            factor.select("date", "symbol", r717.FACTOR_ID),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .join(industry, on=["date", "symbol"], how="left", validate="1:1")
    )
    panel = panel.with_columns(
        r715.r652._directional_percentile_expr("industry_mom_20d", "high").alias("_r721_industry_rank")
    ).with_columns(
        pl.when(
            pl.col(r717.FACTOR_ID).is_not_null() & pl.col("_r721_industry_rank").is_not_null()
        )
        .then(pl.col(r717.FACTOR_ID) - pl.col("_r721_industry_rank"))
        .otherwise(None)
        .alias("a6_industry_profit_price_divergence")
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r721_base_num"),
        base_den.alias("_r721_base_den"),
        (base_num / base_den * 100.0).alias("_r721_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r721_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R721 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr("a6_industry_profit_price_divergence", "high").alias(
            "_r721_a6_high_rank"
        )
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r721_base_num"),
            denominator=pl.col("_r721_base_den"),
            candidate_rank=pl.col("_r721_a6_high_rank"),
            candidate_weight=0.05,
        ).alias("static13_cq_industry_profit_price_divergence_high_w0p05")
    )
    candidate = "static13_cq_industry_profit_price_divergence_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            candidate: baseline.r630.array_digest(item.market_data.fields[candidate]),
        }
    loaded["prepared_by_window"] = prepared
    loaded["score_binding"] = bindings
    loaded["panel"] = score_frame
    diagnostics.update(
        {
            "quarterly_flags": flag_diag,
            "industry_breadth": factor_diag,
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": float(scored.select(pl.col("a6_industry_profit_price_divergence").is_not_null().mean()).item()),
        }
    )
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
