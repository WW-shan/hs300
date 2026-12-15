#!/usr/bin/env python3
"""R725 tests B4 profit and operating-cash-flow improvement synchronization."""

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
import research_r719_industry_cashflow_breadth as r719  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r725_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R725 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R725"
    module.PREFIX = "r725_profit_cashflow_sync"
    module.RUNNER = "scripts/research_r725_profit_cashflow_sync.py"
    module.PLAN = "docs/research-audits/2026-12-16-r725-profit-cashflow-sync-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r725_profit_cashflow_sync_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "b4_profit_cashflow_sync"
    module.CANDIDATE = "static13_cq_profit_cashflow_sync_high_w0p05"
    module.FORMULA = "单季营业利润和经营现金流同时同比改善为高信号，任一依赖缺失为空，高向 0.05。"
    module.RAW_RANK_FIELD = "_r725_b4_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；B4 是盈利与现金流的联合状态，不是新行业因子。",
        "单季利润和现金流都需要同财年连续累计值、上年同季和公告时点；任一缺失则不填零。",
        "B4 是二值同步改善信号，只测试高向 0.05，不扩展权重、方向、状态或参数网格。",
        "只做本地历史诊断，不激活组合、不产生订单或定时任务。",
    ]
    return module


def _cash_or_profit_raw() -> pl.DataFrame:
    # This helper is retained for compatibility with the shared wrapper; B4
    # computes both component flags from the shared R717 and R719 definitions.
    return r717.quarterly_flags([])[0] if False else pl.DataFrame()


def acceleration_panel() -> tuple[pl.DataFrame, dict[str, Any]]:
    income = r717.quarterly_flags(sorted(r717.INCOME.parent.glob("nonexistent")) if False else [])
    del income
    raise RuntimeError("B4 uses sync_panel")


def sync_panel(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    profit, profit_diag = r717.quarterly_flags(symbols)
    cash, cash_diag = r719.cash_quarterly_flags(symbols)
    p = profit.select(
        "symbol",
        "_period",
        "_improved",
        "_effective",
        pl.col("_common_deadline"),
    ).rename({"_improved": "_profit_improved", "_effective": "_profit_effective", "_common_deadline": "_profit_deadline"})
    c = cash.select(
        "symbol",
        "_period",
        "_improved",
        "_effective",
        pl.col("_common_deadline"),
    ).rename({"_improved": "_cash_improved", "_effective": "_cash_effective", "_common_deadline": "_cash_deadline"})
    joined = (
        p.join(c, on=["symbol", "_period"], how="inner", validate="1:1")
        .with_columns(
            pl.when(
                pl.col("_profit_improved").is_not_null()
                & pl.col("_cash_improved").is_not_null()
            )
            .then(
                ((pl.col("_profit_improved") == 1) & (pl.col("_cash_improved") == 1)).cast(pl.Int8)
            )
            .otherwise(None)
            .alias("b4_profit_cashflow_sync")
        )
        .with_columns(
            pl.max_horizontal("_profit_effective", "_cash_effective", "_profit_deadline", "_cash_deadline").alias("_effective")
        )
        .filter(pl.col("b4_profit_cashflow_sync").is_not_null())
        .select("symbol", "_period", "_effective", "b4_profit_cashflow_sync")
        .sort(["symbol", "_effective"])
    )
    return joined, {
        "profit_quarters": profit_diag["valid_yoy_flags"],
        "cash_quarters": cash_diag["valid_yoy_flags"],
        "sync_quarters": joined.height,
        "sync_positive": int(joined["b4_profit_cashflow_sync"].sum()),
        "first_effective": str(joined["_effective"].min()),
        "last_effective": str(joined["_effective"].max()),
    }


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    sync, sync_diag = sync_panel(sorted(panel["symbol"].unique().to_list()))
    from app.data_quality.kline_partitions import non_trading_day_filter

    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(
        non_trading_day_filter() & pl.col("date").is_between(start, end)
    ).select("date", "symbol").sort(["symbol", "date"])
    grid = grid.join_asof(
        sync.sort(["symbol", "_effective"]),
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
    ).join(grid.select("date", "symbol", "b4_profit_cashflow_sync"), on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r725_base_num"),
        base_den.alias("_r725_base_den"),
        (base_num / base_den * 100.0).alias("_r725_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r725_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R725 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr("b4_profit_cashflow_sync", "high").alias(
            "_r725_b4_high_rank"
        )
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r725_base_num"),
            denominator=pl.col("_r725_base_den"),
            candidate_rank=pl.col("_r725_b4_high_rank"),
            candidate_weight=0.05,
        ).alias("static13_cq_profit_cashflow_sync_high_w0p05")
    )
    candidate = "static13_cq_profit_cashflow_sync_high_w0p05"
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
            "quarterly_flags": sync_diag,
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": float(scored.select(pl.col("b4_profit_cashflow_sync").is_not_null().mean()).item()),
        }
    )
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
