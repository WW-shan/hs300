#!/usr/bin/env python3
"""R729 tests C4 rating improvement versus turnover divergence."""

from __future__ import annotations

import importlib.util
import sys
from collections import defaultdict
from datetime import date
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
    spec = importlib.util.spec_from_file_location("_r729_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R729 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R729"
    module.PREFIX = "r729_rating_turnover_divergence"
    module.RUNNER = "scripts/research_r729_rating_turnover_divergence.py"
    module.PLAN = "docs/research-audits/2026-12-16-r729-rating-turnover-divergence-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r729_rating_turnover_divergence_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "c4_rating_turnover_divergence"
    module.CANDIDATE = "static13_cq_rating_turnover_divergence_high_w0p05"
    module.FORMULA = "近60日研报评级变化均值的高向排名，与近20日相对前20日成交额变化的低向排名等权平均，高向 0.05。"
    module.RAW_RANK_FIELD = "_r729_c4_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；R47 评级和本地成交额只解释为历史代理。",
        "R47 缺少原始发布时间，且 2026-10-14 后两市覆盖未确认；窗口覆盖不明则 C4 为空。",
        "评级变化依赖供应商分类，成交额变化受市场整体波动影响；缺失不填零。",
        "只测试高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def _calendar() -> list[date]:
    return sorted(
        date.fromisoformat(path.parent.name.removeprefix("date="))
        for path in (ROOT / "data/kline_index_daily").glob("date=*/part.parquet")
        if "date=2021-06-01" <= path.parent.name <= "date=2026-11-05"
    )


def rating_change(dates: list[date], symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    calendar = _calendar()
    directory = ROOT / "data/research/r47_analyst"
    certified = [day for day in calendar if day <= date(2026, 10, 14)]
    if len(certified) != 1301 or not set(dates).issubset(calendar):
        raise ValueError("R729 R47 calendar mismatch")
    paths = [directory / f"{day}.parquet" for day in certified if (directory / f"{day}.parquet").is_file()]
    source = pl.scan_parquet(paths, include_file_paths="file").select(
        "report_date", "symbol", "rating_change_score",
        pl.col("file").str.extract(r"(\d{4}-\d{2}-\d{2})\.parquet$").str.to_date().alias("partition"),
    ).collect()
    markets, scores, bad = defaultdict(set), defaultdict(list), set()
    for announced, symbol, score, day in source.iter_rows():
        markets[day].add((symbol or "").split(".")[-1])
        if announced != day:
            bad.add(day)
        elif symbol in symbols and score is not None and score == score:
            scores[(day, symbol)].append(float(score))
    trusted = {day for day, exchanges in markets.items() if exchanges >= {"SH", "SZ"}} - bad
    requested = set(dates)
    rows = []
    usable = 0
    for i, day in enumerate(calendar):
        if i < 60 or day not in requested or not trusted.issuperset(calendar[i - 60 : i]):
            continue
        usable += 1
        for symbol in symbols:
            values = [v for d in calendar[i - 60 : i] for v in scores.get((d, symbol), [])]
            if values:
                rows.append((day, symbol, sum(values) / len(values)))
    frame = pl.DataFrame(rows, schema={"date": pl.Date, "symbol": pl.String, "raw": pl.Float64}, orient="row").sort("date", "symbol")
    return frame, {"trusted_days": len(trusted), "usable_signal_days": usable, "source_rows": source.height, "bad_days": len(bad)}


def turnover_change() -> tuple[pl.DataFrame, dict[str, Any]]:
    data = baseline.base()
    panel = data["candidate_panel"]
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    scoped = panel.filter(pl.col("date").is_between(start, end)).sort(["symbol", "date"])
    recent = pl.col("amount").rolling_mean(20).over("symbol")
    previous = pl.col("amount").shift(20).rolling_mean(20).over("symbol")
    changed = scoped.with_columns((recent / previous - 1.0).alias("_turnover_change")).select("date", "symbol", "_turnover_change")
    return changed, {"rows": changed.height, "available": int(changed["_turnover_change"].is_not_null().sum())}


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    dates = data["candidate_panel"].filter(pl.col("date").is_between(start, end)).select("date").unique().sort("date")["date"].to_list()
    symbols = sorted(data["candidate_panel"]["symbol"].unique().to_list())
    rating, rating_diag = rating_change(dates, symbols)
    turnover, turnover_diag = turnover_change()
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(rating, on=["date", "symbol"], how="left", validate="1:1").join(turnover, on=["date", "symbol"], how="left", validate="1:1")
    panel = panel.with_columns(
        r715.r652._directional_percentile_expr("raw", "high").alias("_r729_rating_rank"),
        r715.r652._directional_percentile_expr("_turnover_change", "low").alias("_r729_turnover_rank"),
    ).with_columns(
        pl.when(pl.col("_r729_rating_rank").is_not_null() & pl.col("_r729_turnover_rank").is_not_null())
        .then((pl.col("_r729_rating_rank") + pl.col("_r729_turnover_rank")) / 2.0)
        .otherwise(None)
        .alias("c4_rating_turnover_divergence")
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r729_base_num"), base_den.alias("_r729_base_den"), (base_num / base_den * 100.0).alias("_r729_base_check"))
    max_diff = float(check.select((pl.col("_r729_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R729 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(r715.r652._directional_percentile_expr("c4_rating_turnover_divergence", "high").alias("_r729_c4_high_rank")).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r729_base_num"), denominator=pl.col("_r729_base_den"),
            candidate_rank=pl.col("_r729_c4_high_rank"), candidate_weight=0.05,
        ).alias("static13_cq_rating_turnover_divergence_high_w0p05")
    )
    candidate = "static13_cq_rating_turnover_divergence_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({"rating_source": rating_diag, "turnover_source": turnover_diag, "quarterly_flags": {"not_applicable": True}, "industry_breadth": {"not_applicable": True}, "baseline_reconstruction_max_abs_diff": max_diff, "factor_coverage_full": float(scored.select(pl.col("c4_rating_turnover_divergence").is_not_null().mean()).item())})
    return loaded, diagnostics


def main(argv=None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    module.main(argv)


if __name__ == "__main__":
    main()
