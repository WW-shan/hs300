#!/usr/bin/env python3
"""R738A tests F3 profit quality improvement with industry leadership."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime
import sys
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID="R738A"
PREFIX="r738a_profit_quality_industry_leadership"
RUNNER="scripts/research_r738a_profit_quality_industry_leadership.py"
PLAN="docs/research-audits/2026-12-16-r738-profit-quality-industry-leadership-plan.md"
RESEARCH_PREREGISTRATION="data/factor_research/research/r738a_profit_quality_industry_leadership_preregistration.json"
PREREG=ROOT/RESEARCH_PREREGISTRATION
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402
import research_r717_industry_profit_breadth as r717  # noqa: E402
import research_r719_industry_cashflow_breadth as r719  # noqa: E402


def _base_module():
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r738a_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R738A cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = "R738A"
    module.PREFIX = "r738a_profit_quality_industry_leadership"
    module.RUNNER = "scripts/research_r738a_profit_quality_industry_leadership.py"
    module.PLAN = "docs/research-audits/2026-12-16-r738-profit-quality-industry-leadership-plan.md"
    module.RESEARCH_PREREGISTRATION = "data/factor_research/research/r738a_profit_quality_industry_leadership_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.FACTOR_ID = "f3_profit_quality_industry_leadership"
    module.CANDIDATE = "static13_cq_profit_quality_industry_leadership_high_w0p05"
    module.FORMULA = "盈利质量同步改善排名与行业领涨排名取均值，财务和行业价格可见后高向 0.05。"
    module.RAW_RANK_FIELD = "_r738a_f3_high_rank"
    module.LIMITS = [
        "固定 R630 的 283 只股票；F3 联合使用盈利现金流同步改善和行业动量，不使用未来行业收益。",
        "单季利润和现金流都需要同财年连续累计值、上年同季和公告时点；任一缺失则不填零。",
        "F3 联合检验盈利质量同步改善与行业领涨，不扩展权重、方向、状态或参数网格。",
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
            .alias("f3_profit_quality_industry_leadership")
        )
        .with_columns(
            pl.max_horizontal("_profit_effective", "_cash_effective", "_profit_deadline", "_cash_deadline").alias("_effective")
        )
        .filter(pl.col("f3_profit_quality_industry_leadership").is_not_null())
        .select("symbol", "_period", "_effective", "f3_profit_quality_industry_leadership")
        .sort(["symbol", "_effective"])
    )
    return joined, {
        "profit_quarters": profit_diag["valid_yoy_flags"],
        "cash_quarters": cash_diag["valid_yoy_flags"],
        "sync_quarters": joined.height,
        "sync_positive": int(joined["f3_profit_quality_industry_leadership"].sum()),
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
    from app.factor_research.extended_parameter_data import load_existing_ext_factors
    industry = load_existing_ext_factors(ROOT / "data", {"industry_mom_20d": "industry_mom_20d"})
    panel = panel.join(
        base_scores.select("date", "symbol", "static13_cq"),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(grid.select("date", "symbol", "f3_profit_quality_industry_leadership"), on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r738a_base_num"),
        base_den.alias("_r738a_base_den"),
        (base_num / base_den * 100.0).alias("_r738a_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r738a_base_check") - pl.col("static13_cq")).abs().max()).item() or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R738A baseline reconstruction mismatch: {max_diff}")
    scored = check.join(industry, on=["date", "symbol"], how="left", validate="1:1").with_columns(
        r715.r652._directional_percentile_expr("f3_profit_quality_industry_leadership", "high").alias("_r738a_quality_rank"),
        r715.r652._directional_percentile_expr("industry_mom_20d", "high").alias("_r738a_industry_rank"),
    ).with_columns(
        pl.when(pl.col("_r738a_quality_rank").is_not_null() & pl.col("_r738a_industry_rank").is_not_null())
        .then((pl.col("_r738a_quality_rank") + pl.col("_r738a_industry_rank")) / 2.0)
        .otherwise(None)
        .alias("f3_profit_quality_industry_leadership")
    ).with_columns(
        r715.r652._directional_percentile_expr("f3_profit_quality_industry_leadership", "high").alias("_r738a_f3_high_rank")
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r738a_base_num"),
            denominator=pl.col("_r738a_base_den"),
            candidate_rank=pl.col("_r738a_f3_high_rank"),
            candidate_weight=0.05,
        ).alias("static13_cq_profit_quality_industry_leadership_high_w0p05")
    )
    candidate = "static13_cq_profit_quality_industry_leadership_high_w0p05"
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
            "quarterly_flags": sync_diag, "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": float(scored.select(pl.col("f3_profit_quality_industry_leadership").is_not_null().mean()).item()),
        }
    )
    return loaded, diagnostics


def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    original = _base_module()
    previous_id = original.RESEARCH_ID
    original.RESEARCH_ID = "R738A"
    try:
        payload = original.preregistration_payload(loaded, diagnostics)
    finally:
        original.RESEARCH_ID = previous_id
    payload.update(
        research_id="R738A", research_type="diagnostic_simulation",
        runner="scripts/research_r738a_profit_quality_industry_leadership.py",
        runner_sha256=baseline.sha256(ROOT / "scripts/research_r738a_profit_quality_industry_leadership.py"),
        question="盈利质量同步改善与行业领涨的联合信号，能否在 R714 当前对照上提高成本后收益？",
        hypothesis="盈利质量同步改善且行业相对领涨可能代表基本面与趋势共振，高向 0.05 应改善训练三折平均年化超额和复合收益。",
        falsification_checks=["训练两项增量未同时为正则不入选。", "财务或行业价格缺失时不得填补。"],
    )
    payload["input_hashes"].update({
        "r738a_runner_sha256": baseline.sha256(ROOT / "scripts/research_r738a_profit_quality_industry_leadership.py"),
        "r738a_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r738a_profit_quality_industry_leadership.py"),
        "r738a_plan_sha256": baseline.sha256(ROOT / "docs/research-audits/2026-12-16-r736-profit-low-crowding-plan.md"),
        "r722_frozen_metadata_sha256": baseline.r710.runtime.verify_sidecar(
            baseline.PREREG.with_name("r722_profit_acceleration_preregistration.json")
        ),
    })
    return payload


def report(metrics: dict[str, Any]) -> str:
    return _base_module().report(metrics).replace("# R717 行业盈利改善广度 A1", "# R738A 盈利质量与行业领涨 F3")


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    m = _base_module()
    runs = m.formal_runs(loaded)
    metrics, attachments, _ = m.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id="R738A", research_type="diagnostic_simulation",
        runner="scripts/research_r738a_profit_quality_industry_leadership.py",
        runner_sha256=frozen["runner_sha256"], preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(), conclusion="diagnostic_only", metrics=metrics,
        gate_results={"new_formal_run_count": 24, "active_version": None, "selected_variant": metrics["selection"]["selected_variant"], "validation_confirmed": metrics["validation_confirmation"]["validation_confirmed"]},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=m.LIMITS, negative_knowledge=["F3 联合检验盈利质量同步改善与行业领涨，不扩展权重、方向、状态或参数网格。"],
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
    if {**current, "created_at": frozen["created_at"]} != frozen: raise ValueError("R738A binding drift")
    if args.preflight: print(RESEARCH_ID, digest, "preflight pass"); return
    publication=study(loaded, diagnostics, frozen, digest)
    print(json.dumps({"result": publication, "selection": publication["metrics"]["selection"], "validation": publication["metrics"]["validation_confirmation"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
