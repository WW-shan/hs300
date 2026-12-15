#!/usr/bin/env python3
"""R719 tests A4 industry operating-cash-flow improvement breadth on R714."""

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


def _load_base():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r719_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R719 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R719"
    module.PREFIX = "r719_industry_cashflow_breadth"
    module.RUNNER = "scripts/research_r719_industry_cashflow_breadth.py"
    module.PLAN = "docs/research-audits/2026-12-16-r719-industry-cashflow-breadth-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r719_industry_cashflow_breadth_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "a4_industry_cashflow_breadth"
    module.CANDIDATE = "static13_cq_industry_cashflow_breadth_high_w0p05"
    module.FORMULA = "同季同行单季经营现金流同比改善比例，剔除本股；共同披露期限加三天与全部分量可见日取较晚者，次日起可用。"
    module.RAW_RANK_FIELD = "_r719_a4_high_rank"
    module.INCOME = ROOT / "data/financials/cash_flow/part.parquet"
    module.LIMITS = [
        "固定 R630 的 283 只股票；行业为 R526 重建时点，不是严格发布 vintage。",
        "现金流单季化必须依赖同财年连续累计值，缺季度或上年同季则不可计算；不填零。",
        "A4 与现金质量残差和 A1 共享部分信息，单独结果不能证明独立 alpha。",
        "只测试 A4 高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def cash_quarterly_flags(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    raw = (
        pl.read_parquet(
            ROOT / "data/financials/cash_flow/part.parquet",
            columns=["symbol", "period_end", "announce_date", "net_operating_cash_flow"],
        )
        .filter(pl.col("symbol").is_in(symbols))
        .with_columns(
            pl.col("symbol").cast(pl.String),
            pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(),
            pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date().alias("_announce"),
            pl.col("net_operating_cash_flow").cast(pl.Float64).alias("_ocf"),
        )
        .sort(["symbol", "period_end", "_announce"])
        .unique(subset=["symbol", "period_end"], keep="last")
        .sort(["symbol", "period_end"])
        .with_columns(
            (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period"),
            base_deadline().alias("_deadline"),
        )
        .with_columns(
            pl.when((pl.col("_announce") > pl.col("period_end")) & (pl.col("_announce") <= pl.col("_deadline")))
            .then(pl.col("_announce"))
            .otherwise(pl.col("_deadline") + pl.duration(days=3))
            .alias("_pit")
        )
        .with_columns(
            pl.col("_period").shift(1).over("symbol").alias("_prev_period"),
            pl.col("_ocf").shift(1).over("symbol").alias("_prev_ocf"),
            pl.col("_pit").shift(1).over("symbol").alias("_prev_pit"),
        )
        .with_columns(
            pl.when(pl.col("period_end").dt.quarter() == 1)
            .then(pl.col("_ocf"))
            .when((pl.col("_prev_period").is_not_null()) & (pl.col("_period") - pl.col("_prev_period") == 1))
            .then(pl.col("_ocf") - pl.col("_prev_ocf"))
            .otherwise(None)
            .alias("_q_ocf"),
            pl.when(pl.col("period_end").dt.quarter() == 1)
            .then(pl.col("_pit"))
            .when((pl.col("_prev_period").is_not_null()) & (pl.col("_period") - pl.col("_prev_period") == 1))
            .then(pl.max_horizontal("_pit", "_prev_pit"))
            .otherwise(None)
            .alias("_q_available"),
        )
        .filter(pl.col("_q_ocf").is_finite() & pl.col("_q_available").is_not_null())
    )
    current = raw.select(
        "symbol",
        "_period",
        pl.col("_q_ocf").alias("_current_q"),
        pl.col("_q_available").alias("_current_available"),
        (pl.col("_deadline") + pl.duration(days=3)).alias("_common_deadline"),
    )
    prior = current.select(
        "symbol",
        (pl.col("_period") + 4).alias("_period"),
        pl.col("_current_q").alias("_prior_q"),
        pl.col("_current_available").alias("_prior_available"),
    )
    flags = (
        current.join(prior, on=["symbol", "_period"], how="inner", validate="1:1")
        .with_columns((pl.col("_current_q") > pl.col("_prior_q")).cast(pl.Int8).alias("_improved"))
        .with_columns(pl.max_horizontal("_common_deadline", "_current_available", "_prior_available").alias("_available"))
        .with_columns((pl.col("_available") + pl.duration(days=1)).alias("_effective"))
        .select("symbol", pl.col("_period").cast(pl.Int32), "_improved", "_effective", "_common_deadline")
        .sort(["symbol", "_effective"])
    )
    if flags.filter(pl.col("_effective") <= pl.col("_common_deadline")).height:
        raise RuntimeError("R719 factor became visible before common disclosure deadline")
    return flags, {
        "quarterly_rows": raw.height,
        "valid_yoy_flags": flags.height,
        "flag_symbols": flags["symbol"].n_unique(),
        "first_effective": str(flags["_effective"].min()),
        "last_effective": str(flags["_effective"].max()),
    }


def base_deadline() -> pl.Expr:
    year, month = pl.col("period_end").dt.year(), pl.col("period_end").dt.month()
    return (
        pl.when(month == 3).then(pl.date(year, 4, 30))
        .when(month == 6).then(pl.date(year, 8, 31))
        .when(month == 9).then(pl.date(year, 10, 31))
        .when(month == 12).then(pl.date(year + 1, 4, 30))
        .otherwise(pl.col("period_end") + pl.duration(days=120))
    )


def main(argv=None) -> None:
    module = _load_base()
    module.quarterly_flags = cash_quarterly_flags

    original_payload = module.preregistration_payload

    def payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
        plan = original_payload(loaded, diagnostics)
        params = plan["parameters"]
        params["source_results"]["r717_result"] = baseline.r710.runtime.verify_sidecar(
            baseline.r710.PREREG.with_name("r717_industry_profit_breadth_result.json")
        )
        params["source_results"]["r718b_result"] = baseline.r710.runtime.verify_sidecar(
            baseline.r710.PREREG.with_name("r718b_industry_breadth_overlap_result.json")
        )
        plan["input_hashes"]["cash_flow_part_sha256"] = baseline.sha256(
            ROOT / "data/financials/cash_flow/part.parquet"
        )
        plan["input_hashes"]["r719_runner_sha256"] = baseline.sha256(ROOT / module.RUNNER)
        plan["input_hashes"]["r719_plan_sha256"] = baseline.sha256(ROOT / module.PLAN)
        plan["input_hashes"]["r717_result_sha256"] = params["source_results"]["r717_result"]
        plan["input_hashes"]["r718b_result_sha256"] = params["source_results"]["r718b_result"]
        return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")

    module.preregistration_payload = payload
    module.main(argv)


if __name__ == "__main__":
    main()
