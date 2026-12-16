#!/usr/bin/env python3
"""R752 tests C5 analyst retention and low margin-buying crowding."""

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
import research_r712_analyst_retention as retention  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r752_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R752 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R752"
    module.PREFIX = "r752_c5_analyst_retention_margin_level"
    module.RUNNER = "scripts/research_r752_c5_analyst_retention_margin_level.py"
    module.TEST_FILE = "backend/tests/test_research_r752_c5_analyst_retention_margin_level.py"
    module.PLAN = "docs/research-audits/2026-12-17-r752-c5-analyst-retention-margin-level-plan.md"
    module.RESEARCH_PREREGISTRATION = (
        "data/factor_research/research/"
        "r752_c5_analyst_retention_margin_level_preregistration.json"
    )
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "c5_analyst_retention_margin_level"
    module.CANDIDATE = "static13_cq_analyst_retention_margin_level_high_w0p05"
    module.FORMULA = (
        "相邻60日券商覆盖机构留存率高向排名，与严格次交易日可用的月末融资买入"
        "占成交额水平低向排名，两者等权后高向 0.05；任一端缺失保持对照。"
    )
    module.RAW_RANK_FIELD = "_r752_c5_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；R47 研报和 R50 融资快照只解释为本地历史重建代理。",
        "R47 缺少原始发布时间，2026-10-14 后两市档案不完整；覆盖不足保持 null。",
        "R50 是融资买盘占成交额代理，不是净融资或余额变化；新快照缺股不沿用旧值。",
        "只测试修复时点后的固定高向 0.05；不扩展权重、方向、状态或期限网格。",
    ]
    return module


def combine_c5_raw(frame: pl.DataFrame) -> pl.DataFrame:
    """Combine high retention rank with low margin-buying crowding rank."""
    return frame.with_columns(
        r715.r652._directional_percentile_expr("raw", "high").alias("_r752_research_high"),
        r715.r652._directional_percentile_expr("r708_raw", "low").alias("_r752_margin_low"),
    ).with_columns(
        pl.when(
            pl.col("_r752_research_high").is_not_null()
            & pl.col("_r752_margin_low").is_not_null()
        )
        .then((pl.col("_r752_research_high") + pl.col("_r752_margin_low")) / 2.0)
        .otherwise(None)
        .alias("c5_analyst_retention_margin_level")
    )


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    quotes = data["candidate_panel"].filter(pl.col("date").is_between(start, end))
    dates = quotes.select("date").unique().sort("date")["date"].to_list()
    symbols = sorted(quotes["symbol"].unique().to_list())
    research, research_diag = retention.raw_factor(dates, symbols)
    margin_frame = margin.margin_panel(data["candidate_panel"])
    margin_diag = {
        "snapshots": len(margin.snapshot_paths()),
        "mapped_rows": margin_frame.height,
        "mapped_non_null": margin_frame.filter(pl.col("r708_raw").is_not_null()).height,
        "first_signal_date": str(margin_frame.filter(pl.col("r708_raw").is_not_null())["date"].min()),
        "last_signal_date": str(margin_frame.filter(pl.col("r708_raw").is_not_null())["date"].max()),
    }
    panel = (
        panel.join(
            base_scores.select("date", "symbol", "static13_cq"),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .join(research, on=["date", "symbol"], how="left", validate="1:1")
        .join(
            margin_frame,
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
    )
    panel = combine_c5_raw(panel)
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r752_base_num"),
        base_den.alias("_r752_base_den"),
        (base_num / base_den * 100.0).alias("_r752_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r752_base_check") - pl.col("static13_cq")).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R752 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(
            "c5_analyst_retention_margin_level", "high"
        ).alias("_r752_c5_high_rank")
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r752_base_num"),
            denominator=pl.col("_r752_base_den"),
            candidate_rank=pl.col("_r752_c5_high_rank"),
            candidate_weight=0.05,
        ).alias("static13_cq_analyst_retention_margin_level_high_w0p05")
    )
    candidate = "static13_cq_analyst_retention_margin_level_high_w0p05"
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
    signal_scored = scored.filter(pl.col("date").is_between(start, end))
    valid_rows = int(
        signal_scored.select(
            pl.col("c5_analyst_retention_margin_level").is_not_null().sum()
        ).item()
    )
    diagnostics.update({
        "analyst_source": research_diag,
        "margin_source": margin_diag,
        "quarterly_flags": {"not_applicable": True},
        "industry_breadth": {"not_applicable": True},
        "baseline_reconstruction_max_abs_diff": max_diff,
        "factor_coverage_full": valid_rows / (len(dates) * len(symbols)),
        "score_panel_coverage": valid_rows / signal_scored.height,
        "valid_rows": valid_rows,
        "valid_days": signal_scored.filter(
            pl.col("c5_analyst_retention_margin_level").is_not_null()
        )["date"].n_unique(),
        "signal_window_rows": signal_scored.height,
        "full_grid_rows": len(dates) * len(symbols),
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
            "r752_runner_sha256": baseline.sha256(ROOT / module.RUNNER),
            "r752_test_sha256": baseline.sha256(ROOT / module.TEST_FILE),
            "r752_plan_sha256": baseline.sha256(ROOT / module.PLAN),
        })
        result["question"] = (
            "券商覆盖留存率高且融资买入拥挤低时，C5 能否在 R714 当前对照上提高成本后收益？"
        )
        result["hypothesis"] = (
            "机构持续跟踪且融资买盘未拥挤的股票可能具有独立的信息优势，"
            "固定高向 0.05 在训练折带来正的成本后相对收益增量。"
        )
        result["parameters"]["plan"] = module.PLAN
        result["parameters"]["score_diagnostics"] = diagnostics
        result["falsification_checks"] = [
            "训练两项增量未同时为正则不入选。",
            "两种来源任一端缺失、覆盖不明或当前快照缺股时保持缺失，不填零。",
            "未取得验证双正前不能称历史确认；C5 不等同于 C1/C3。",
        ]
        result["gates"]["known_limits"] = module.LIMITS
        return result

    module.preregistration_payload = payload
    module.main(argv)


if __name__ == "__main__":
    main()
