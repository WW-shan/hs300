#!/usr/bin/env python3
"""R723 tests B2 operating-cash-flow improvement acceleration."""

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
    spec = importlib.util.spec_from_file_location("_r723_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R723 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R723"
    module.PREFIX = "r723_cashflow_acceleration"
    module.RUNNER = "scripts/research_r723_cashflow_acceleration.py"
    module.PLAN = "docs/research-audits/2026-12-16-r723-cashflow-acceleration-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r723_cashflow_acceleration_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "b2_cashflow_acceleration"
    module.CANDIDATE = "static13_cq_cashflow_acceleration_high_w0p05"
    module.FORMULA = "本季单季经营现金流同比增量除以上年同季正总资产，再减上一季同口径指标，高向 0.05。"
    module.RAW_RANK_FIELD = "_r723_b2_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；行业不参与 B2，财务时点使用本地快照重建。",
        "单季经营现金流需要同财年连续累计值，同比需要上年同季，加速度需要上一季；任一依赖缺失则不填零。",
        "总资产使用上年同季资产负债表并按公告日可见；不将净利润、应计或现金流比率替代经营现金流。",
        "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def _cash_or_profit_raw() -> pl.DataFrame:
    raw = (
        pl.read_parquet(
            ROOT / "data/financials/cash_flow/part.parquet",
            columns=["symbol", "period_end", "announce_date", "net_operating_cash_flow"],
        )
        .with_columns(
            pl.col("symbol").cast(pl.String),
            pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(),
            pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date().alias("_announce"),
            pl.col("net_operating_cash_flow").cast(pl.Float64).alias("_op"),
        )
        .sort(["symbol", "period_end", "_announce"])
        .unique(subset=["symbol", "period_end"], keep="last")
        .sort(["symbol", "period_end"])
        .with_columns(
            (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period"),
            r717._deadline().alias("_deadline"),
        )
        .with_columns(
            pl.when((pl.col("_announce") > pl.col("period_end")) & (pl.col("_announce") <= pl.col("_deadline")))
            .then(pl.col("_announce"))
            .otherwise(pl.col("_deadline") + pl.duration(days=3))
            .alias("_pit")
        )
        .with_columns(
            pl.col("_period").shift(1).over("symbol").alias("_prev_period"),
            pl.col("_op").shift(1).over("symbol").alias("_prev_op"),
            pl.col("_pit").shift(1).over("symbol").alias("_prev_pit"),
        )
        .with_columns(
            pl.when(pl.col("period_end").dt.quarter() == 1)
            .then(pl.col("_op"))
            .when((pl.col("_prev_period").is_not_null()) & (pl.col("_period") - pl.col("_prev_period") == 1))
            .then(pl.col("_op") - pl.col("_prev_op"))
            .otherwise(None)
            .alias("_q_op"),
            pl.when(pl.col("period_end").dt.quarter() == 1)
            .then(pl.col("_pit"))
            .when((pl.col("_prev_period").is_not_null()) & (pl.col("_period") - pl.col("_prev_period") == 1))
            .then(pl.max_horizontal("_pit", "_prev_pit"))
            .otherwise(None)
            .alias("_q_available"),
        )
        .filter(pl.col("_q_op").is_finite() & pl.col("_q_available").is_not_null())
    )
    return raw


def acceleration_panel() -> tuple[pl.DataFrame, dict[str, Any]]:
    income = _cash_or_profit_raw()
    balance = (
        pl.read_parquet(
            ROOT / "data/financials/balance_sheet/part.parquet",
            columns=["symbol", "period_end", "announce_date", "total_assets"],
        )
        .with_columns(
            pl.col("symbol").cast(pl.String),
            pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(),
            pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date().alias("_announce"),
            pl.col("total_assets").cast(pl.Float64),
        )
        .sort(["symbol", "period_end", "_announce"])
        .unique(subset=["symbol", "period_end"], keep="last")
        .with_columns(
            (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period"),
            r717._deadline().alias("_deadline"),
        )
        .with_columns(
            pl.when((pl.col("_announce") > pl.col("period_end")) & (pl.col("_announce") <= pl.col("_deadline")))
            .then(pl.col("_announce"))
            .otherwise(pl.col("_deadline") + pl.duration(days=3))
            .alias("_pit")
        )
        .filter(pl.col("total_assets") > 0)
        .select("symbol", "_period", pl.col("total_assets").alias("_assets"), pl.col("_pit").alias("_asset_available"))
    )
    prior_income = income.select(
        "symbol",
        (pl.col("_period") + 4).alias("_period"),
        pl.col("_q_op").alias("_prior_q_op"),
        pl.col("_q_available").alias("_prior_available"),
    )
    current = income.select("symbol", "_period", "_q_op", "_q_available", "_deadline")
    prior_assets = balance.select(
        "symbol",
        (pl.col("_period") + 4).alias("_period"),
        pl.col("_assets").alias("_prior_assets"),
        pl.col("_asset_available").alias("_prior_asset_available"),
    )
    g = (
        current.join(prior_income, on=["symbol", "_period"], how="inner", validate="1:1")
        .join(prior_assets, on=["symbol", "_period"], how="left", validate="1:1")
        .with_columns(
            pl.when(
                pl.col("_q_op").is_not_null()
                & pl.col("_prior_q_op").is_not_null()
                & pl.col("_prior_assets").is_not_null()
            )
            .then((pl.col("_q_op") - pl.col("_prior_q_op")) / pl.col("_prior_assets"))
            .otherwise(None)
            .alias("_g")
        )
        .with_columns(
            pl.max_horizontal(
                "_q_available",
                "_prior_available",
                "_prior_asset_available",
                pl.col("_deadline") + pl.duration(days=3),
            ).alias("_available")
        )
        .with_columns((pl.col("_available") + pl.duration(days=1)).alias("_effective"))
    )
    previous = g.select(
        "symbol",
        (pl.col("_period") + 1).alias("_period"),
        pl.col("_g").alias("_previous_g"),
        pl.col("_effective").alias("_previous_effective"),
    )
    result = (
        g.join(previous, on=["symbol", "_period"], how="left", validate="1:1")
        .with_columns(
            pl.when(pl.col("_g").is_not_null() & pl.col("_previous_g").is_not_null())
            .then(pl.col("_g") - pl.col("_previous_g"))
            .otherwise(None)
            .alias("b2_cashflow_acceleration")
        )
        .filter(pl.col("b2_cashflow_acceleration").is_not_null())
        .select(
            "symbol",
            "_period",
            "_effective",
            "_previous_effective",
            "b2_cashflow_acceleration",
            "_g",
            "_previous_g",
        )
        .sort(["symbol", "_effective"])
    )
    return result, {
        "cashflow_quarters": income.height,
        "acceleration_quarters": result.height,
        "first_effective": str(result["_effective"].min()),
        "last_effective": str(result["_effective"].max()),
    }


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    accel, accel_diag = acceleration_panel()
    from app.data_quality.kline_partitions import non_trading_day_filter

    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(
        non_trading_day_filter() & pl.col("date").is_between(start, end)
    ).select("date", "symbol").sort(["symbol", "date"])
    grid = grid.join_asof(
        accel.sort(["symbol", "_effective"]),
        left_on="date",
        right_on="_effective",
        by="symbol",
        strategy="backward",
    )
    panel = panel.join(
        base_scores.select("date", "symbol", "static13_cq"),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(grid.select("date", "symbol", "b2_cashflow_acceleration"), on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r722_base_num"),
        base_den.alias("_r722_base_den"),
        (base_num / base_den * 100.0).alias("_r722_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r722_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R722 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr("b2_cashflow_acceleration", "high").alias(
            "_r723_b2_high_rank"
        )
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r722_base_num"),
            denominator=pl.col("_r722_base_den"),
            candidate_rank=pl.col("_r723_b2_high_rank"),
            candidate_weight=0.05,
        ).alias("static13_cq_cashflow_acceleration_high_w0p05")
    )
    candidate = "static13_cq_cashflow_acceleration_high_w0p05"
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
            "quarterly_flags": accel_diag,
            "industry_breadth": {"not_applicable": True},
            "acceleration_quarters": accel_diag,
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": float(scored.select(pl.col("b2_cashflow_acceleration").is_not_null().mean()).item()),
        }
    )
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
