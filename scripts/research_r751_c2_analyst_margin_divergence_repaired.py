#!/usr/bin/env python3
"""R751 tests a month-contiguous, next-day C2 analyst/margin inverse hypothesis."""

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

import research_r708_margin_flow as margin  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402
import research_r726_analyst_margin_divergence as r726  # noqa: E402


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r751_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R751 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R751"
    module.PREFIX = "r751_c2_analyst_margin_divergence_repaired"
    module.RUNNER = "scripts/research_r751_c2_analyst_margin_divergence_repaired.py"
    module.TEST_FILE = "backend/tests/test_research_r751_c2_analyst_margin_divergence_repaired.py"
    module.PLAN = "docs/research-audits/2026-12-17-r751-c2-repaired-plan.md"
    module.RESEARCH_PREREGISTRATION = (
        "data/factor_research/research/"
        "r751_c2_analyst_margin_divergence_repaired_preregistration.json"
    )
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "c2_analyst_margin_divergence_repaired"
    module.CANDIDATE = "static13_cq_analyst_margin_divergence_repaired_high_w0p05"
    module.FORMULA = (
        "相邻60日券商覆盖机构数变化做低向排名，与严格相邻月份、次交易日可用的"
        "融资买入占成交额变化做高向排名，等权平均后高向 0.05。"
    )
    module.RAW_RANK_FIELD = "_r751_c2_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；R47 研报和 R50 融资快照只解释为本地历史重建代理。",
        "R47 缺少原始发布时间，2026-10-14 后两市档案不完整；覆盖不足保持 null。",
        "R50 买入占比是融资买盘代理，不是净融资或余额变化；严格相邻月份与次交易日可用。",
        "只测试修复后的固定高向 0.05；不扩展权重、方向、状态或期限网格。",
    ]
    return module


def month_contiguous_margin_change(monthly: pl.DataFrame) -> pl.DataFrame:
    """Compute changes only from the immediately preceding calendar month."""
    required = {"snapshot_date", "symbol", "_p"}
    if missing := required - set(monthly.columns):
        raise ValueError(f"monthly margin frame missing columns: {sorted(missing)}")
    if monthly.select(["snapshot_date", "symbol"]).is_duplicated().any():
        raise ValueError("monthly margin frame has duplicate snapshot/symbol rows")
    current = monthly.with_columns(
        (pl.col("snapshot_date").dt.year() * 12 + pl.col("snapshot_date").dt.month()).alias("_month")
    )
    previous = current.select(
        "symbol", (pl.col("_month") + 1).alias("_month"), pl.col("_p").alias("_prev_p")
    )
    return current.join(previous, on=["symbol", "_month"], how="left", validate="1:1").with_columns(
        (pl.col("_p") - pl.col("_prev_p")).alias("_margin_change")
    ).select("snapshot_date", "symbol", "_margin_change")


def strict_snapshot_mapping(
    quotes: pl.DataFrame, snapshots: pl.DataFrame, monthly: pl.DataFrame
) -> pl.DataFrame:
    """Map each snapshot only to the first trading day strictly after it."""
    calendar = quotes.select("date").unique().sort("date").join_asof(
        snapshots.select("snapshot_date").unique().sort("snapshot_date"),
        left_on="date",
        right_on="snapshot_date",
        strategy="backward",
        allow_exact_matches=False,
    )
    return (
        quotes.select("date", "symbol")
        .join(calendar, on="date", how="left")
        .join(
            monthly.select("snapshot_date", "symbol", "_margin_change"),
            on=["snapshot_date", "symbol"],
            how="left",
            validate="m:1",
        )
        .select("date", "symbol", "_margin_change")
        .sort(["date", "symbol"])
    )


def repaired_margin_change() -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = margin.snapshot_paths()
    flows = pl.scan_parquet(paths).select(
        "symbol", "snapshot_date", "exchange", "financing_buy"
    ).collect()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    quotes = data["candidate_panel"].filter(pl.col("date").is_between(start, end)).select(
        "date", "symbol", "amount"
    )
    paired = flows.join(
        quotes.rename({"date": "snapshot_date"}), on=["snapshot_date", "symbol"], how="inner"
    )
    buy, amount = pl.col("financing_buy").cast(pl.Float64), pl.col("amount").cast(pl.Float64)
    ratio = buy / amount
    valid = buy.is_finite() & (buy >= 0) & amount.is_finite() & (amount > 0) & ratio.is_finite()
    group = ["snapshot_date", "exchange"]
    count = pl.len().over(group)
    rank = ratio.rank(method="average").over(group)
    current = paired.filter(valid).select(
        "snapshot_date",
        "symbol",
        pl.when(count >= margin.MIN_STOCKS).then(rank / count).otherwise(None).alias("_p"),
    )
    monthly = month_contiguous_margin_change(current)
    frame = strict_snapshot_mapping(quotes, flows, monthly)
    return frame, {
        "snapshots": len(paths),
        "paired_rows": paired.height,
        "valid_snapshot_rows": current.height,
        "valid_change_rows": monthly.filter(pl.col("_margin_change").is_not_null()).height,
        "snapshot_dates": flows.select("snapshot_date").n_unique(),
        "mapped_rows": frame.height,
        "mapped_non_null": frame.filter(pl.col("_margin_change").is_not_null()).height,
        "first_signal_date": str(frame.filter(pl.col("_margin_change").is_not_null())["date"].min()),
        "last_signal_date": str(frame.filter(pl.col("_margin_change").is_not_null())["date"].max()),
    }


def combine_c2_raw(frame: pl.DataFrame) -> pl.DataFrame:
    """Combine low coverage-change rank with high margin-change rank."""
    return frame.with_columns(
        r715.r652._directional_percentile_expr("raw", "low").alias("_r751_research_low"),
        r715.r652._directional_percentile_expr("_margin_change", "high").alias(
            "_r751_margin_high"
        ),
    ).with_columns(
        pl.when(
            pl.col("_r751_research_low").is_not_null()
            & pl.col("_r751_margin_high").is_not_null()
        )
        .then((pl.col("_r751_research_low") + pl.col("_r751_margin_high")) / 2.0)
        .otherwise(None)
        .alias("c2_analyst_margin_divergence_repaired")
    )


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    dates = (
        data["candidate_panel"].filter(pl.col("date").is_between(start, end))
        .select("date").unique().sort("date")["date"].to_list()
    )
    symbols = sorted(data["candidate_panel"]["symbol"].unique().to_list())
    research, research_diag = r726.analyst_change(dates, symbols)
    margin_frame, margin_diag = repaired_margin_change()
    panel = (
        panel.join(
            base_scores.select("date", "symbol", "static13_cq"),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .join(research, on=["date", "symbol"], how="left", validate="1:1")
        .join(margin_frame, on=["date", "symbol"], how="left", validate="1:1")
    )
    panel = combine_c2_raw(panel)
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r751_base_num"),
        base_den.alias("_r751_base_den"),
        (base_num / base_den * 100.0).alias("_r751_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r751_base_check") - pl.col("static13_cq")).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R751 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(
            "c2_analyst_margin_divergence_repaired", "high"
        ).alias("_r751_c2_high_rank")
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r751_base_num"),
            denominator=pl.col("_r751_base_den"),
            candidate_rank=pl.col("_r751_c2_high_rank"),
            candidate_weight=0.05,
        ).alias("static13_cq_analyst_margin_divergence_repaired_high_w0p05")
    )
    candidate = "static13_cq_analyst_margin_divergence_repaired_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(
        ["date", "symbol"]
    )
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            candidate: baseline.r630.array_digest(item.market_data.fields[candidate]),
        }
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = (
        prepared,
        bindings,
        score_frame,
    )
    diagnostics.update({
        "analyst_source": research_diag,
        "margin_source": margin_diag,
        "quarterly_flags": {"not_applicable": True},
        "industry_breadth": {"not_applicable": True},
        "baseline_reconstruction_max_abs_diff": max_diff,
        "factor_coverage_full": float(
            scored.select(pl.col("c2_analyst_margin_divergence_repaired").is_not_null().mean()).item()
        ),
        "valid_days": scored.filter(
            pl.col("c2_analyst_margin_divergence_repaired").is_not_null()
        )["date"].n_unique(),
    })
    return loaded, diagnostics


def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module.build_scores = build_scores
    original_payload = module.preregistration_payload

    def payload(loaded: Any, diagnostics: Any) -> dict[str, Any]:
        result = original_payload(loaded, diagnostics)
        for key in ("r717_runner_sha256", "r717_test_sha256", "r717_plan_sha256"):
            result["input_hashes"].pop(key, None)
        result["input_hashes"].update({
            "r751_runner_sha256": baseline.sha256(ROOT / module.RUNNER),
            "r751_test_sha256": baseline.sha256(ROOT / module.TEST_FILE),
            "r751_plan_sha256": baseline.sha256(ROOT / module.PLAN),
        })
        result["question"] = (
            "修复月份连续性和次交易日可见时点后，覆盖下降与融资买盘上升的 C2 "
            "能否在 R714 当前对照上提高成本后收益？"
        )
        result["hypothesis"] = (
            "券商覆盖下降与严格相邻月份融资买入占比上升的联合低关注信号，"
            "固定高向 0.05 可能在训练折带来正的相对收益增量。"
        )
        result["parameters"]["plan"] = module.PLAN
        result["parameters"]["score_diagnostics"] = diagnostics
        result["falsification_checks"] = [
            "训练两项增量未同时为正则不入选。",
            "月份缺失、前一月份不连续或当前快照缺股时不得沿用旧值。",
            "未取得验证双正前不能称历史确认；C2 不是冻结 C1 的严格反向。",
        ]
        result["gates"]["known_limits"] = module.LIMITS
        return result

    module.preregistration_payload = payload
    module.main(argv)


if __name__ == "__main__":
    main()
