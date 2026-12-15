#!/usr/bin/env python3
"""R732 tests D3 retained-holder quantity change."""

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
    spec = importlib.util.spec_from_file_location("_r732_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R732 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R732"
    module.PREFIX = "r732_holder_retained_quantity"
    module.RUNNER = "scripts/research_r732_holder_retained_quantity.py"
    module.PLAN = "docs/research-audits/2026-12-16-r732-holder-retained-quantity-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r732_holder_retained_quantity_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "d3_holder_retained_quantity"
    module.CANDIDATE = "static13_cq_holder_retained_quantity_high_w0p05"
    module.FORMULA = "相邻完整季度前十大流通股东中留存股东持股数量的份额变化均值，较晚公告后首个交易日可见，高向 0.05。"
    module.RAW_RANK_FIELD = "_r732_d3_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；股东名单为 R87 历史代理，公告日期为重建时点。",
        "只配对相邻完整季度，缺名单、季度断档或公告不完整时为空；不跨缺季沿用。",
        "D3 只看身份留存股东的持股数量变化，不把新进入或退出股东当成留存者。",
        "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def concentration_panel(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    directory = ROOT / "data/research/r87_sina_holder_full"
    paths = [directory / f"{symbol}.parquet" for symbol in sorted(symbols)]
    source = pl.scan_parquet(paths).select("symbol", "period_end", "announce_date", "holder_rank", "holder_name", "hold_shares").collect()
    by_quarter = defaultdict(dict)
    for symbol, end, announce, rank, name, shares in source.iter_rows():
        if not end or (end.month, end.day) not in {(3, 31), (6, 30), (9, 30), (12, 31)}:
            continue
        by_quarter[(symbol, end)][rank] = (announce, (name or "").strip(), shares)
    rows = []
    for (symbol, end), holders in by_quarter.items():
        if set(holders) != set(range(1, 11)):
            continue
        if any(announce is None or name in {"", "-", "--", "无", "N/A", "None", "null"} or shares is None or shares <= 0 for announce, name, shares in holders.values()):
            continue
        visible = max(announce for announce, _, _ in holders.values())
        previous = by_quarter.get((symbol, _previous_quarter(end)))
        if not previous or set(previous) != set(range(1, 11)):
            continue
        old = {name: shares for _, name, shares in previous.values() if name not in {"", "-", "--", "无", "N/A", "None", "null"}}
        retained = [(name, shares) for _, name, shares in holders.values() if name in old and old[name] > 0]
        if not retained:
            continue
        quantity_change = sum((shares - old[name]) / old[name] for name, shares in retained) / len(retained)
        prev_visible = max(announce for announce, _, _ in previous.values())
        rows.append((symbol, end, max(visible, prev_visible), quantity_change))
    frame = pl.DataFrame(rows, schema={"symbol": pl.String, "period_end": pl.Date, "visible": pl.Date, "quantity_change": pl.Float64}, orient="row")
    frame = frame.with_columns((pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period")).sort(["symbol", "_period"]).with_columns(
        pl.col("_period").shift(1).over("symbol").alias("_prev_period")
    ).filter(pl.col("_period") - pl.col("_prev_period") == 1).with_columns(
        (pl.col("visible") + pl.duration(days=1)).alias("_effective")
    )
    return frame.select("symbol", "_period", "_effective", "quantity_change").rename({"quantity_change": "d3_holder_retained_quantity"}).sort(["symbol", "_effective"]), {
        "source_rows": source.height,
        "quarters": len(by_quarter),
        "paired_quarters": frame.height,
    }


def _previous_quarter(value):
    year, month = value.year, value.month
    if month == 3:
        return __import__("datetime").date(year - 1, 12, 31)
    if month == 6:
        return __import__("datetime").date(year, 3, 31)
    if month == 9:
        return __import__("datetime").date(year, 6, 30)
    return __import__("datetime").date(year, 9, 30)


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(pl.col("date").is_between(start, end)).select("date", "symbol").sort(["symbol", "date"])
    symbols = sorted(grid["symbol"].unique().to_list())
    holder, holder_diag = concentration_panel(symbols)
    grid = grid.join_asof(
        holder.sort(["symbol", "_effective"]), left_on="date", right_on="_effective", by="symbol", strategy="backward"
    )
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(
        grid.select("date", "symbol", "d3_holder_retained_quantity"), on=["date", "symbol"], how="left", validate="1:1"
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r730_base_num"), base_den.alias("_r730_base_den"), (base_num / base_den * 100.0).alias("_r730_base_check"))
    max_diff = float(check.select((pl.col("_r730_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R730 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(r715.r652._directional_percentile_expr("d3_holder_retained_quantity", "high").alias("_r732_d3_high_rank")).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r730_base_num"), denominator=pl.col("_r730_base_den"),
            candidate_rank=pl.col("_r732_d3_high_rank"), candidate_weight=0.05,
        ).alias("static13_cq_holder_retained_quantity_high_w0p05")
    )
    candidate = "static13_cq_holder_retained_quantity_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({"holder_source": holder_diag, "quarterly_flags": {"not_applicable": True}, "industry_breadth": {"not_applicable": True}, "baseline_reconstruction_max_abs_diff": max_diff, "factor_coverage_full": float(scored.select(pl.col("d3_holder_retained_quantity").is_not_null().mean()).item())})
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
