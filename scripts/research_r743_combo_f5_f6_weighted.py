#!/usr/bin/env python3
"""R743 tests a single training-evidence weighted F5-F6 portfolio exposure."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from datetime import datetime
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID="R743"
PREFIX="r743_combo_f5_f6_weighted"
RUNNER="scripts/research_r743_combo_f5_f6_weighted.py"
PLAN="docs/research-audits/2026-12-16-r736-profit-low-crowding-plan.md"
RESEARCH_PREREGISTRATION="data/factor_research/research/r743_combo_f5_f6_weighted_preregistration.json"
PREREG=ROOT/RESEARCH_PREREGISTRATION
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402
import research_r717_industry_profit_breadth as r717  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r743_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R743 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R743"
    module.PREFIX = "r743_combo_f5_f6_weighted"
    module.RUNNER = "scripts/research_r743_combo_f5_f6_weighted.py"
    module.PLAN = "docs/research-audits/2026-12-16-r736-profit-low-crowding-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r743_combo_f5_f6_weighted_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "combo_f5_f6_weighted_profit_industry"
    module.CANDIDATE = "static13_cq_combo_f5_f6_weighted_profit_industry_w0p10"
    module.FORMULA = "依据 F5/F6 已冻结训练期增量强度固定 3:1 加权，总候选权重 0.10。"
    module.RAW_RANK_FIELD = "_r743_weighted_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；F1 只使用本地 PIT 财务与历史成交额，不联网补数。",
        "单季利润需要同财年连续累计值，同比需要上年同季，加速度需要上一季；任一依赖缺失则不填零。",
        "总资产使用上年同季资产负债表并按公告日可见；金融企业和其他行业不做额外门槛。",
        "只测试联合信号高向 0.05，不扩展方向、权重、状态或参数网格。",
    ]
    return module


def _cash_or_profit_raw() -> pl.DataFrame:
    raw = (
        pl.read_parquet(
            ROOT / "data/financials/income/part.parquet",
            columns=["symbol", "period_end", "announce_date", "operating_profit"],
        )
        .with_columns(
            pl.col("symbol").cast(pl.String),
            pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(),
            pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date().alias("_announce"),
            pl.col("operating_profit").cast(pl.Float64).alias("_op"),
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
            .alias("b1_profit_acceleration")
        )
        .filter(pl.col("b1_profit_acceleration").is_not_null())
        .select(
            "symbol",
            "_period",
            "_effective",
            "_previous_effective",
            "b1_profit_acceleration",
            "_g",
            "_previous_g",
        )
        .sort(["symbol", "_effective"])
    )
    return result, {
        "income_quarters": income.height,
        "acceleration_quarters": result.height,
        "first_effective": str(result["_effective"].min()),
        "last_effective": str(result["_effective"].max()),
    }


def activity_expansion_panel() -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = sorted((ROOT / "data/kline_daily_enriched").glob("date=*/part.parquet"))
    raw = pl.scan_parquet([str(path) for path in paths]).select("date", "symbol", "amount").collect().with_columns(
        pl.col("date").cast(pl.Date), pl.col("symbol").cast(pl.String), pl.col("amount").cast(pl.Float64)
    )
    raw = raw.sort(["symbol", "date"]).with_columns(
        pl.col("amount").rolling_mean(20).over("symbol").alias("_recent"),
        pl.col("amount").shift(20).rolling_mean(20).over("symbol").alias("_previous"),
    ).with_columns(
        pl.when((pl.col("_recent").is_not_null()) & (pl.col("_previous") > 0))
        .then(pl.col("_recent") / pl.col("_previous") - 1.0)
        .otherwise(None)
        .alias("_crowding")
    )
    frame = raw.select("date", "symbol", "_crowding").filter(pl.col("_crowding").is_not_null())
    return frame, {"rows": frame.height, "available": int(frame["_crowding"].is_not_null().sum())}


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    import research_r741_industry_strength_stock_weakness as f6
    panel, base_scores, diagnostics = r715._base_frame()
    f5_panel, f5_diag = build_f5()
    from app.factor_research.extended_parameter_data import load_existing_ext_factors
    factors = load_existing_ext_factors(ROOT / "data", {"industry_mom_20d": "industry_mom_20d", "stock_rel_industry_20d": "stock_rel_industry_20d"})
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(f5_panel, on=["date", "symbol"], how="left", validate="1:1").join(factors, on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r743_base_num"), base_den.alias("_r743_base_den"), (base_num / base_den * 100.0).alias("_r743_base_check"))
    max_diff = float(check.select((pl.col("_r743_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R743 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr("f5_profit_activity_expansion", "high").alias("_r743_f5_rank"),
        r715.r652._directional_percentile_expr("industry_mom_20d", "high").alias("_r743_industry_rank"),
        r715.r652._directional_percentile_expr("stock_rel_industry_20d", "low").alias("_r743_relative_rank"),
    ).with_columns(
        pl.when(pl.col("_r743_f5_rank").is_not_null() & pl.col("_r743_industry_rank").is_not_null() & pl.col("_r743_relative_rank").is_not_null())
        .then(0.75 * pl.col("_r743_f5_rank") + 0.25 * ((pl.col("_r743_industry_rank") + pl.col("_r743_relative_rank")) / 2.0))
        .otherwise(None)
        .alias("combo_f5_f6_weighted_profit_industry")
    ).with_columns(
        r715.r652._directional_percentile_expr("combo_f5_f6_weighted_profit_industry", "high").alias("_r743_weighted_high_rank")
    ).with_columns(
        r715.r664._composite_score_expr(numerator=pl.col("_r743_base_num"), denominator=pl.col("_r743_base_den"), candidate_rank=pl.col("_r743_weighted_high_rank"), candidate_weight=0.10).alias("static13_cq_combo_f5_f6_weighted_profit_industry_w0p10")
    )
    candidate = "static13_cq_combo_f5_f6_weighted_profit_industry_w0p10"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({"quarterly_flags": f5_diag, "combo_coverage": float(scored.select(pl.col("combo_f5_f6_weighted_profit_industry").is_not_null().mean()).item()), "factor_coverage_full": float(scored.select(pl.col("combo_f5_f6_weighted_profit_industry").is_not_null().mean()).item()), "baseline_reconstruction_max_abs_diff": max_diff})
    return loaded, diagnostics


def build_f5() -> tuple[pl.DataFrame, dict[str, Any]]:
    accel, accel_diag = acceleration_panel()
    activity, activity_diag = activity_expansion_panel()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    panel, _, _ = r715._base_frame()
    grid = panel.filter(pl.col("date").is_between(start, end)).select("date", "symbol").sort(["symbol", "date"])
    grid = grid.join_asof(accel.sort(["symbol", "_effective"]), left_on="date", right_on="_effective", by="symbol", strategy="backward").join(activity.sort(["symbol", "date"]), on=["date", "symbol"], how="left", validate="1:1")
    grid = grid.with_columns(
        r715.r652._directional_percentile_expr("b1_profit_acceleration", "high").alias("_f5_profit_rank"),
        r715.r652._directional_percentile_expr("_crowding", "high").alias("_f5_activity_rank"),
    ).with_columns(pl.when(pl.col("_f5_profit_rank").is_not_null() & pl.col("_f5_activity_rank").is_not_null()).then((pl.col("_f5_profit_rank") + pl.col("_f5_activity_rank")) / 2.0).otherwise(None).alias("f5_profit_activity_expansion"))
    return grid.select("date", "symbol", "f5_profit_activity_expansion"), {"accel": accel_diag, "activity": activity_diag}

def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    original = _base_module()
    previous_id = original.RESEARCH_ID
    original.RESEARCH_ID = "R743"
    try:
        payload = original.preregistration_payload(loaded, diagnostics)
    finally:
        original.RESEARCH_ID = previous_id
    payload.update(
        research_id="R743", research_type="diagnostic_simulation",
        runner="scripts/research_r743_combo_f5_f6_weighted.py",
        runner_sha256=baseline.sha256(ROOT / "scripts/research_r743_combo_f5_f6_weighted.py"),
        question="依据训练期增量强度加权后的 F5/F6 组合，能否在 R714 当前对照上提高成本后收益？",
        hypothesis="训练期增量较强的 F5 获得 75% 组合暴露、F6 获得 25%，固定总权重 0.10，应改善训练三折平均年化超额和复合收益。",
        falsification_checks=["训练两项增量未同时为正则不入选。", "任一机制缺失时不得填补。"],
    )
    payload["input_hashes"].update({
        "r743_runner_sha256": baseline.sha256(ROOT / "scripts/research_r743_combo_f5_f6_weighted.py"),
        "r743_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r743_combo_f5_f6_weighted.py"),
        "r743_plan_sha256": baseline.sha256(ROOT / "docs/research-audits/2026-12-16-r736-profit-low-crowding-plan.md"),
        "r722_frozen_metadata_sha256": baseline.r710.runtime.verify_sidecar(
            baseline.PREREG.with_name("r722_profit_acceleration_preregistration.json")
        ),
    })
    return payload


def report(metrics: dict[str, Any]) -> str:
    return _base_module().report(metrics).replace("# R717 行业盈利改善广度 A1", "# R743 依据训练期增量强度的 F5/F6 组合暴露")


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    m = _base_module()
    runs = m.formal_runs(loaded)
    metrics, attachments, _ = m.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id="R743", research_type="diagnostic_simulation",
        runner="scripts/research_r743_combo_f5_f6_weighted.py",
        runner_sha256=frozen["runner_sha256"], preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(), conclusion="diagnostic_only", metrics=metrics,
        gate_results={"new_formal_run_count": 24, "active_version": None, "selected_variant": metrics["selection"]["selected_variant"], "validation_confirmed": metrics["validation_confirmation"]["validation_confirmed"]},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=m.LIMITS, negative_knowledge=["R743 只检验依据训练期增量强度固定的 3:1 组合，不扩展方向、权重或参数网格。"],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(ROOT / "data", preregistration_path=PREREG, result=result, markdown=report(metrics), operation=PREFIX + "_published", attachments=attachments)


def main(argv=None) -> None:
    import argparse, json
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(json.dumps({"runs": 24, "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]), "coverage": diagnostics["factor_coverage_full"], "quarterly": diagnostics["quarterly_flags"]}, ensure_ascii=False)); return
    if args.freeze_preregistration:
        raw=(json.dumps(preregistration_payload(loaded, diagnostics), ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode(); baseline.r710.source.engine._write_immutable(PREREG, raw); print(RESEARCH_ID, PREREG); return
    frozen=json.loads(PREREG.read_bytes()); digest=baseline.r710.runtime.verify_sidecar(PREREG); current=preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen: raise ValueError("R743 binding drift")
    if args.preflight: print(RESEARCH_ID, digest, "preflight pass"); return
    publication=study(loaded, diagnostics, frozen, digest)
    print(json.dumps({"result": publication, "selection": publication["metrics"]["selection"], "validation": publication["metrics"]["validation_confirmation"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
