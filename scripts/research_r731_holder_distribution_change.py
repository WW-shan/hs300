#!/usr/bin/env python3
"""R731 tests D2 full top-ten holder distribution change."""

from __future__ import annotations

import importlib.util
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r731_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R731 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R731"
    module.PREFIX = "r731_holder_distribution_change"
    module.RUNNER = "scripts/research_r731_holder_distribution_change.py"
    module.PLAN = "docs/research-audits/2026-12-16-r731-holder-distribution-change-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r731_holder_distribution_change_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "d2_holder_distribution_change"
    module.CANDIDATE = "static13_cq_holder_distribution_change_high_w0p05"
    module.FORMULA = "相邻完整季度前十名流通股东持股数份额平方和之差，较晚公告后首个交易日可见，高向 0.05。"
    module.RAW_RANK_FIELD = "_r731_d2_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。",
        "使用完整前十名，缺任一排名、公告日期缺失或季度断档时为空；不跨缺季沿用。",
        "前十名内部集中度变化与 R711 身份留存不同，也不能代表全部流通股东。",
        "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def distribution_panel(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    directory = ROOT / "data/research/r87_sina_holder_full"
    paths = [directory / f"{symbol}.parquet" for symbol in sorted(symbols)]
    source = pl.scan_parquet(paths).select("symbol", "period_end", "announce_date", "holder_rank", "hold_shares").collect()
    by_quarter = defaultdict(dict)
    for symbol, end, announce, rank, shares in source.iter_rows():
        if not end or (end.month, end.day) not in {(3, 31), (6, 30), (9, 30), (12, 31)}:
            continue
        by_quarter[(symbol, end)][rank] = (announce, shares)
    rows = []
    for (symbol, end), holders in by_quarter.items():
        if set(holders) != set(range(1, 11)):
            continue
        values = [holders[rank] for rank in range(1, 11)]
        if any(announce is None or shares is None or shares <= 0 for announce, shares in values):
            continue
        total = sum(shares for _, shares in values)
        if total <= 0:
            continue
        concentration = sum((shares / total) ** 2 for _, shares in values)
        visible = max(announce for announce, _ in values)
        rows.append((symbol, end, visible, concentration))
    frame = pl.DataFrame(rows, schema={"symbol": pl.String, "period_end": pl.Date, "visible": pl.Date, "concentration": pl.Float64}, orient="row")
    frame = frame.with_columns((pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period"))
    frame = frame.sort(["symbol", "_period"]).with_columns(
        pl.col("_period").shift(1).over("symbol").alias("_prev_period"),
        pl.col("concentration").shift(1).over("symbol").alias("_prev_concentration"),
        pl.col("visible").shift(1).over("symbol").alias("_prev_visible"),
    ).filter(pl.col("_period") - pl.col("_prev_period") == 1).with_columns(
        (pl.col("concentration") - pl.col("_prev_concentration")).alias("d2_holder_distribution_change"),
        pl.max_horizontal("visible", "_prev_visible").alias("_effective"),
    ).filter(pl.col("d2_holder_distribution_change").is_not_null()).with_columns((pl.col("_effective") + pl.duration(days=1)).alias("_effective"))
    return frame.select("symbol", "_period", "_effective", "d2_holder_distribution_change").sort(["symbol", "_effective"]), {
        "source_rows": source.height,
        "quarters": len(by_quarter),
        "paired_quarters": frame.height,
    }


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(pl.col("date").is_between(start, end)).select("date", "symbol").sort(["symbol", "date"])
    symbols = sorted(grid["symbol"].unique().to_list())
    holder, holder_diag = distribution_panel(symbols)
    grid = grid.join_asof(holder.sort(["symbol", "_effective"]), left_on="date", right_on="_effective", by="symbol", strategy="backward")
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(
        grid.select("date", "symbol", "d2_holder_distribution_change"), on=["date", "symbol"], how="left", validate="1:1"
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r731_base_num"), base_den.alias("_r731_base_den"), (base_num / base_den * 100.0).alias("_r731_base_check"))
    max_diff = float(check.select((pl.col("_r731_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R731 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(r715.r652._directional_percentile_expr("d2_holder_distribution_change", "high").alias("_r731_d2_high_rank")).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r731_base_num"), denominator=pl.col("_r731_base_den"),
            candidate_rank=pl.col("_r731_d2_high_rank"), candidate_weight=0.05,
        ).alias("static13_cq_holder_distribution_change_high_w0p05")
    )
    candidate = "static13_cq_holder_distribution_change_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({"holder_source": holder_diag, "quarterly_flags": {"not_applicable": True}, "industry_breadth": {"not_applicable": True}, "baseline_reconstruction_max_abs_diff": max_diff, "factor_coverage_full": float(scored.select(pl.col("d2_holder_distribution_change").is_not_null().mean()).item())})
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
