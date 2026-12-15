#!/usr/bin/env python3
"""R739 tests F4 low margin crowding with price breakout."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from datetime import datetime
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID="R739"
PREFIX="r739_low_margin_breakout"
RUNNER="scripts/research_r739_low_margin_breakout.py"
PLAN="docs/research-audits/2026-12-16-r739-low-margin-breakout-plan.md"
RESEARCH_PREREGISTRATION="data/factor_research/research/r739_low_margin_breakout_preregistration.json"
PREREG=ROOT/RESEARCH_PREREGISTRATION
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402
import research_r717_industry_profit_breadth as r717  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r739_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R739 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R739"
    module.PREFIX = "r739_low_margin_breakout"
    module.RUNNER = "scripts/research_r739_low_margin_breakout.py"
    module.PLAN = "docs/research-audits/2026-12-16-r739-low-margin-breakout-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r739_low_margin_breakout_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "f4_low_margin_breakout"
    module.CANDIDATE = "static13_cq_low_margin_breakout_high_w0p05"
    module.FORMULA = "融资买入拥挤低向排名与价格突破高向排名取均值，融资快照和价格历史可见后高向 0.05。"
    module.RAW_RANK_FIELD = "_r739_f4_high_rank"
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


def margin_breakout_panel(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    from research_r708_margin_flow import snapshot_paths
    paths = snapshot_paths()
    flows = pl.scan_parquet(paths, include_file_paths="_file").select("_file", "symbol", "snapshot_date", "financing_buy").collect()
    flows = flows.with_columns(pl.col("snapshot_date").cast(pl.Date), pl.col("symbol").cast(pl.String), pl.col("financing_buy").cast(pl.Float64))
    quotes = pl.scan_parquet([str(path) for path in sorted((ROOT / "data/kline_daily_enriched").glob("date=*/part.parquet"))]).select("date", "symbol", "amount", "close").collect().with_columns(pl.col("date").cast(pl.Date), pl.col("symbol").cast(pl.String), pl.col("amount").cast(pl.Float64), pl.col("close").cast(pl.Float64))
    quotes = quotes.sort(["symbol", "date"]).with_columns(pl.col("close").rolling_max(20).over("symbol").alias("_high20"), pl.col("amount").rolling_mean(20).over("symbol").alias("_amount20"))
    quotes = quotes.with_columns(pl.when((pl.col("_high20") > 0) & pl.col("close").is_not_null()).then(pl.col("close") / pl.col("_high20") - 1.0).otherwise(None).alias("_breakout_distance"))
    flows = flows.join(quotes.select("date", "symbol", "_amount20"), left_on=["snapshot_date", "symbol"], right_on=["date", "symbol"], how="left", validate="1:1")
    flows = flows.with_columns(pl.when(pl.col("_amount20") > 0).then(pl.col("financing_buy") / pl.col("_amount20")).otherwise(None).alias("_margin_ratio"))
    flows = flows.filter(pl.col("_margin_ratio").is_not_null()).sort(["symbol", "snapshot_date"]).with_columns(pl.col("_margin_ratio").shift(1).over("symbol").alias("_prev_margin_ratio"))
    flows = flows.with_columns((pl.col("_margin_ratio") - pl.col("_prev_margin_ratio")).alias("_margin_change"))
    calendar = quotes.select("date").unique().sort("date").join_asof(flows.select("snapshot_date").unique().sort("snapshot_date"), left_on="date", right_on="snapshot_date", strategy="backward", allow_exact_matches=False)
    calendar = calendar.join(pl.DataFrame({"symbol": sorted(symbols)}), how="cross")
    mapped = calendar.join(flows.select("snapshot_date", "symbol", "_margin_change").unique(subset=["snapshot_date", "symbol"], keep="last"), on=["snapshot_date", "symbol"], how="left", validate="m:1")
    out = mapped.join(quotes.select("date", "symbol", "_breakout_distance"), on=["date", "symbol"], how="left", validate="1:1").filter(pl.col("_margin_change").is_not_null() & pl.col("_breakout_distance").is_not_null())
    return out.select("date", "symbol", "_margin_change", "_breakout_distance"), {"margin_rows": out.height, "source_snapshots": len(paths)}

def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    margin, margin_diag = margin_breakout_panel(sorted(panel["symbol"].unique().to_list()))
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    grid = panel.filter(pl.col("date").is_between(start, end)).select("date", "symbol").sort(["symbol", "date"])
    grid = grid.join(margin.sort(["symbol", "date"]), on=["date", "symbol"], how="left", validate="1:1")
    panel = panel.join(base_scores.select("date", "symbol", "static13_cq"), on=["date", "symbol"], how="left", validate="1:1").join(
        grid.select("date", "symbol", "_margin_change", "_breakout_distance"), on=["date", "symbol"], how="left", validate="1:1"
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(base_num.alias("_r739_base_num"), base_den.alias("_r739_base_den"), (base_num / base_den * 100.0).alias("_r739_base_check"))
    max_diff = float(check.select((pl.col("_r739_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R739 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr("_margin_change", "low").alias("_r739_margin_rank"),
        r715.r652._directional_percentile_expr("_breakout_distance", "high").alias("_r739_breakout_rank"),
    ).with_columns(
        pl.when(pl.col("_r739_margin_rank").is_not_null() & pl.col("_r739_breakout_rank").is_not_null())
        .then((pl.col("_r739_margin_rank") + pl.col("_r739_breakout_rank")) / 2.0)
        .otherwise(None)
        .alias("f4_low_margin_breakout")
    ).with_columns(
        r715.r652._directional_percentile_expr("f4_low_margin_breakout", "high").alias("_r739_f4_high_rank")
    ).with_columns(
        r715.r664._composite_score_expr(numerator=pl.col("_r739_base_num"), denominator=pl.col("_r739_base_den"), candidate_rank=pl.col("_r739_f4_high_rank"), candidate_weight=0.05).alias("static13_cq_low_margin_breakout_high_w0p05")
    )
    candidate = "static13_cq_low_margin_breakout_high_w0p05"
    score_frame = scored.select("date", "symbol", "static13_cq", candidate).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [candidate])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], candidate: baseline.r630.array_digest(item.market_data.fields[candidate])}
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = prepared, bindings, score_frame
    diagnostics.update({"quarterly_flags": {"not_applicable": True}, "margin": margin_diag, "baseline_reconstruction_max_abs_diff": max_diff, "factor_coverage_full": float(scored.select(pl.col("f4_low_margin_breakout").is_not_null().mean()).item())})
    return loaded, diagnostics

def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    original = _base_module()
    previous_id = original.RESEARCH_ID
    original.RESEARCH_ID = "R739"
    try:
        payload = original.preregistration_payload(loaded, diagnostics)
    finally:
        original.RESEARCH_ID = previous_id
    payload.update(
        research_id="R739", research_type="diagnostic_simulation",
        runner="scripts/research_r739_low_margin_breakout.py",
        runner_sha256=baseline.sha256(ROOT / "scripts/research_r739_low_margin_breakout.py"),
        question="低融资拥挤与价格突破的联合信号，能否在 R714 当前对照上提高成本后收益？",
        hypothesis="价格突破但融资买盘不拥挤可能代表上涨尚未被杠杆过度推动，高向 0.05 应改善训练三折平均年化超额和复合收益。",
        falsification_checks=["训练两项增量未同时为正则不入选。", "融资快照或价格历史缺失时不得填补。"],
    )
    payload["input_hashes"].update({
        "r739_runner_sha256": baseline.sha256(ROOT / "scripts/research_r739_low_margin_breakout.py"),
        "r739_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r739_low_margin_breakout.py"),
        "r739_plan_sha256": baseline.sha256(ROOT / "docs/research-audits/2026-12-16-r739-low-margin-breakout-plan.md"),
        "r722_frozen_metadata_sha256": baseline.r710.runtime.verify_sidecar(
            baseline.PREREG.with_name("r722_profit_acceleration_preregistration.json")
        ),
    })
    return payload


def report(metrics: dict[str, Any]) -> str:
    return _base_module().report(metrics).replace("# R717 行业盈利改善广度 A1", "# R739 低融资拥挤与价格突破 F4")


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    m = _base_module()
    runs = m.formal_runs(loaded)
    metrics, attachments, _ = m.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id="R739", research_type="diagnostic_simulation",
        runner="scripts/research_r739_low_margin_breakout.py",
        runner_sha256=frozen["runner_sha256"], preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(), conclusion="diagnostic_only", metrics=metrics,
        gate_results={"new_formal_run_count": 24, "active_version": None, "selected_variant": metrics["selection"]["selected_variant"], "validation_confirmed": metrics["validation_confirmation"]["validation_confirmed"]},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=m.LIMITS, negative_knowledge=["F4 只检验低融资拥挤与价格突破的联合信号，不扩展方向、权重或参数网格。"],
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
    if {**current, "created_at": frozen["created_at"]} != frozen: raise ValueError("R739 binding drift")
    if args.preflight: print(RESEARCH_ID, digest, "preflight pass"); return
    publication=study(loaded, diagnostics, frozen, digest)
    print(json.dumps({"result": publication, "selection": publication["metrics"]["selection"], "validation": publication["metrics"]["validation_confirmation"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
