#!/usr/bin/env python3
"""R726 tests C1 analyst coverage increase versus margin-buy crowding decrease."""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r708_margin_flow as margin  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r726_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R726 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R726"
    module.PREFIX = "r726_analyst_margin_divergence"
    module.RUNNER = "scripts/research_r726_analyst_margin_divergence.py"
    module.PLAN = "docs/research-audits/2026-12-16-r726-analyst-margin-divergence-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r726_analyst_margin_divergence_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "c1_analyst_margin_divergence"
    module.CANDIDATE = "static13_cq_analyst_margin_divergence_high_w0p05"
    module.FORMULA = "相邻60日券商覆盖机构数变化的高向排名，与相邻月末融资买盘变化低向排名的等权均值，高向 0.05。"
    module.RAW_RANK_FIELD = "_r726_c1_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；R47 研报和 R50 融资快照只解释为本地历史代理。",
        "R47 缺少原始发布时间，且 2026-10-14 后两市覆盖未确认；任一端覆盖不明则 C1 为空。",
        "融资快照偿还量不全，不能解释为完整融资余额变化；缺失不填零。",
        "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def _calendar() -> list[date]:
    return sorted(
        date.fromisoformat(path.parent.name.removeprefix("date="))
        for path in (ROOT / "data/kline_index_daily").glob("date=*/part.parquet")
        if "date=2021-06-01" <= path.parent.name <= "date=2026-11-05"
    )


def analyst_change(dates: list[date], symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    calendar = _calendar()
    directory = ROOT / "data/research/r47_analyst"
    certified = [day for day in calendar if day <= date(2026, 10, 14)]
    if len(certified) != 1301 or not set(dates).issubset(calendar):
        raise ValueError("R726 R47 calendar mismatch")
    paths = [directory / f"{day}.parquet" for day in certified if (directory / f"{day}.parquet").is_file()]
    source = pl.scan_parquet(paths, include_file_paths="file").select(
        "report_date",
        "symbol",
        "institution",
        pl.col("file").str.extract(r"(\d{4}-\d{2}-\d{2})\.parquet$").str.to_date().alias("partition"),
    ).collect()
    markets, reports, bad = defaultdict(set), defaultdict(set), set()
    for announced, symbol, institution, day in source.iter_rows():
        markets[day].add((symbol or "").split(".")[-1])
        name = (institution or "").strip()
        if announced != day or name in {"", "-", "--", "无", "None", "null", "N/A"}:
            bad.add(day)
        elif symbol in symbols:
            reports[day].add((symbol, name))
    trusted = {day for day, exchanges in markets.items() if exchanges >= {"SH", "SZ"}} - bad
    requested = set(dates)
    rows = []
    usable = 0
    for i, day in enumerate(calendar):
        if i < 120 or day not in requested or not trusted.issuperset(calendar[i - 120 : i]):
            continue
        usable += 1
        prior = set().union(*(reports[d] for d in calendar[i - 120 : i - 60]))
        recent = set().union(*(reports[d] for d in calendar[i - 60 : i]))
        before, after = Counter(s for s, _ in prior), Counter(s for s, _ in recent)
        for symbol in symbols:
            a, b = before[symbol], after[symbol]
            rows.append((day, symbol, (b - a) / max(a, 1)))
    frame = pl.DataFrame(rows, schema={"date": pl.Date, "symbol": pl.String, "raw": pl.Float64}, orient="row").sort("date", "symbol")
    return frame, {
        "trusted_days": len(trusted),
        "usable_signal_days": usable,
        "source_rows": source.height,
        "bad_days": len(bad),
    }


def margin_change() -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = margin.snapshot_paths()
    flows = pl.scan_parquet(paths).select("symbol", "snapshot_date", "exchange", "financing_buy").collect()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    quotes = data["candidate_panel"].filter(pl.col("date").is_between(start, end)).select("date", "symbol", "amount")
    paired = flows.join(quotes.rename({"date": "snapshot_date"}), on=["snapshot_date", "symbol"], how="inner")
    buy, amount = pl.col("financing_buy").cast(pl.Float64), pl.col("amount").cast(pl.Float64)
    valid = buy.is_finite() & (buy >= 0) & amount.is_finite() & (amount > 0)
    ratio = buy / amount
    group = ["snapshot_date", "exchange"]
    count = pl.len().over(group)
    rank = ratio.rank(method="average").over(group)
    monthly = paired.filter(valid).select(
        "snapshot_date", "symbol", pl.when(count >= margin.MIN_STOCKS).then(rank / count).otherwise(None).alias("_p")
    ).sort(["symbol", "snapshot_date"]).with_columns(pl.col("_p").shift(1).over("symbol").alias("_prev_p")).with_columns(
        (pl.col("_p") - pl.col("_prev_p")).alias("_margin_change")
    )
    calendar = quotes.select("date").unique().sort("date").join_asof(
        monthly.select("snapshot_date").unique().sort("snapshot_date"), left_on="date", right_on="snapshot_date", strategy="backward"
    )
    frame = quotes.select("date", "symbol").join(calendar, on="date", how="left").join(
        monthly.select("snapshot_date", "symbol", "_margin_change"), on=["snapshot_date", "symbol"], how="left", validate="m:1"
    ).select("date", "symbol", "_margin_change").sort("date", "symbol")
    return frame, {"snapshots": len(paths), "paired_rows": paired.height, "valid_rows": monthly.filter(pl.col("_margin_change").is_not_null()).height}


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    dates = data["candidate_panel"].filter(pl.col("date").is_between(start, end)).select("date").unique().sort("date")["date"].to_list()
    symbols = sorted(data["candidate_panel"]["symbol"].unique().to_list())
    research, research_diag = analyst_change(dates, symbols)
    margin_frame, margin_diag = margin_change()
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(research, on=["date", "symbol"], how="left", validate="1:1").join(margin_frame, on=["date", "symbol"], how="left", validate="1:1")
    panel = panel.with_columns(
        r715.r652._directional_percentile_expr("raw", "high").alias("_r726_research_rank"),
        r715.r652._directional_percentile_expr("_margin_change", "low").alias("_r726_margin_rank"),
    ).with_columns(
        pl.when(pl.col("_r726_research_rank").is_not_null() & pl.col("_r726_margin_rank").is_not_null())
        .then((pl.col("_r726_research_rank") + pl.col("_r726_margin_rank")) / 2.0)
        .otherwise(None)
        .alias("c1_analyst_margin_divergence")
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r726_base_num"), base_den.alias("_r726_base_den"), (base_num / base_den * 100.0).alias("_r726_base_check"))
    max_diff = float(check.select((pl.col("_r726_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R726 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(r715.r652._directional_percentile_expr("c1_analyst_margin_divergence", "high").alias("_r726_c1_high_rank")).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r726_base_num"), denominator=pl.col("_r726_base_den"),
            candidate_rank=pl.col("_r726_c1_high_rank"), candidate_weight=0.05,
        ).alias("static13_cq_analyst_margin_divergence_high_w0p05")
    )
    candidate = "static13_cq_analyst_margin_divergence_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({
        "analyst_source": research_diag,
        "margin_source": margin_diag,
        "quarterly_flags": {"not_applicable": True},
        "industry_breadth": {"not_applicable": True},
        "baseline_reconstruction_max_abs_diff": max_diff,
        "factor_coverage_full": float(scored.select(pl.col("c1_analyst_margin_divergence").is_not_null().mean()).item()),
    })
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
