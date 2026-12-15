#!/usr/bin/env python3
"""R717 tests A1 industry operating-profit improvement breadth on R714."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r652a_factor_reuse_residual_grid as r652  # noqa: E402
import research_r664_factor_reuse as r664  # noqa: E402
import research_r711_holder_retention as r711  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R717"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r717_industry_profit_breadth"
RUNNER = "scripts/research_r717_industry_profit_breadth.py"
PLAN = "docs/research-audits/2026-12-15-r717-industry-profit-breadth-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r717_industry_profit_breadth_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
FACTOR_ID = "a1_industry_profit_breadth"
CANDIDATE = "static13_cq_industry_profit_breadth_high_w0p05"
FORMULA = "同季同行单季营业利润同比改善比例，剔除本股；共同披露期限加三天与全部分量可见日取较晚者，次日起可用。"
LIMITS = [
    "固定 R630 的 283 只股票，存在幸存者和重复选择偏差；行业为 R526 重建时点，不是严格发布 vintage。",
    "财务数据是本地修订快照；单季利润需要同财年连续累计值，同比需要上年同季，任一依赖缺失则不可计算。",
    "仅使用共同披露期限后可见的同行，至少 5 个同行才计算；小行业和缺公告企业不计入分母。",
    "只研究高向 0.05 的 A1，不扩展权重、方向、状态和参数网格，不激活组合。",
]
RAW_RANK_FIELD = "_r717_a1_high_rank"
INCOME = ROOT / "data/financials/income/part.parquet"
INDUSTRY = ROOT / "data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet"


def _deadline() -> pl.Expr:
    year, month = pl.col("period_end").dt.year(), pl.col("period_end").dt.month()
    return (
        pl.when(month == 3).then(pl.date(year, 4, 30))
        .when(month == 6).then(pl.date(year, 8, 31))
        .when(month == 9).then(pl.date(year, 10, 31))
        .when(month == 12).then(pl.date(year + 1, 4, 30))
        .otherwise(pl.col("period_end") + pl.duration(days=120))
    )


def quarterly_flags(symbols: list[str]) -> tuple[pl.DataFrame, dict[str, Any]]:
    raw = (
        pl.read_parquet(INCOME, columns=["symbol", "period_end", "announce_date", "operating_profit"])
        .filter(pl.col("symbol").is_in(symbols))
        .with_columns(
            pl.col("symbol").cast(pl.String),
            pl.col("period_end").cast(pl.String).str.slice(0, 10).str.to_date(),
            pl.col("announce_date").cast(pl.String).str.slice(0, 10).str.to_date().alias("_announce"),
            pl.col("operating_profit").cast(pl.Float64),
        )
        .sort(["symbol", "period_end", "_announce"])
        .unique(subset=["symbol", "period_end"], keep="last")
        .sort(["symbol", "period_end"])
        .with_columns(
            (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias("_period"),
            _deadline().alias("_deadline"),
        )
        .with_columns(
            pl.when((pl.col("_announce") > pl.col("period_end")) & (pl.col("_announce") <= pl.col("_deadline")))
            .then(pl.col("_announce"))
            .otherwise(pl.col("_deadline") + pl.duration(days=3))
            .alias("_pit")
        )
        .with_columns(
            pl.col("_period").shift(1).over("symbol").alias("_prev_period"),
            pl.col("operating_profit").shift(1).over("symbol").alias("_prev_op"),
            pl.col("_pit").shift(1).over("symbol").alias("_prev_pit"),
        )
        .with_columns(
            pl.when(pl.col("period_end").dt.quarter() == 1)
            .then(pl.col("operating_profit"))
            .when(
                (pl.col("_prev_period").is_not_null())
                & (pl.col("_period") - pl.col("_prev_period") == 1)
            )
            .then(pl.col("operating_profit") - pl.col("_prev_op"))
            .otherwise(None)
            .alias("_q_op"),
            pl.when(pl.col("period_end").dt.quarter() == 1)
            .then(pl.col("_pit"))
            .when(
                (pl.col("_prev_period").is_not_null())
                & (pl.col("_period") - pl.col("_prev_period") == 1)
            )
            .then(pl.max_horizontal("_pit", "_prev_pit"))
            .otherwise(None)
            .alias("_q_available"),
        )
        .filter(pl.col("_q_op").is_finite() & pl.col("_q_available").is_not_null())
    )
    current = raw.select(
        "symbol",
        "_period",
        pl.col("_q_op").alias("_current_q"),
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
        .with_columns(
            pl.max_horizontal("_common_deadline", "_current_available", "_prior_available").alias("_available")
        )
        .with_columns((pl.col("_available") + pl.duration(days=1)).alias("_effective"))
        .select(
            "symbol",
            pl.col("_period").cast(pl.Int32),
            "_improved",
            "_effective",
            "_common_deadline",
        )
        .sort(["symbol", "_effective"])
    )
    if flags.filter(pl.col("_effective") <= pl.col("_common_deadline")).height:
        raise RuntimeError("R717 factor became visible before the common disclosure deadline")
    return flags, {
        "quarterly_rows": raw.height,
        "valid_yoy_flags": flags.height,
        "flag_symbols": flags["symbol"].n_unique(),
        "first_effective": str(flags["_effective"].min()),
        "last_effective": str(flags["_effective"].max()),
    }


def industry_breadth(flags: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    data = baseline.base()
    candidate_panel = data["candidate_panel"]
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    from app.data_quality.kline_partitions import non_trading_day_filter

    grid = candidate_panel.filter(
        non_trading_day_filter() & pl.col("date").is_between(start, end)
    ).select("date", "symbol").unique().sort(["symbol", "date"])
    history = pl.read_parquet(INDUSTRY).sort(["symbol", "effective_date"])
    grid = grid.join_asof(
        history,
        left_on="date",
        right_on="effective_date",
        by="symbol",
        strategy="backward",
    ).sort(["symbol", "date"])
    latest = grid.join_asof(
        flags.sort(["symbol", "_effective"]),
        left_on="date",
        right_on="_effective",
        by="symbol",
        strategy="backward",
    ).filter(pl.col("_improved").is_not_null() & pl.col("industry_pit").is_not_null())
    totals = latest.group_by(["date", "_period", "industry_pit"]).agg(
        pl.len().cast(pl.Int32).alias("_total"),
        pl.col("_improved").sum().cast(pl.Int32).alias("_sum"),
    )
    joined = latest.join(
        totals, on=["date", "_period", "industry_pit"], how="left", validate="m:1"
    )
    peers = (pl.col("_total") - 1).cast(pl.Float64)
    value = (pl.col("_sum") - pl.col("_improved")).cast(pl.Float64) / peers
    result = joined.with_columns(
        pl.when(peers >= 5.0).then(value).otherwise(None).alias(FACTOR_ID),
        peers.alias("_peer_count"),
    ).select("date", "symbol", FACTOR_ID, "_peer_count", "_period")
    full = grid.select("date", "symbol").join(
        result.select("date", "symbol", FACTOR_ID, "_peer_count"),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).sort(["date", "symbol"])
    valid = full.filter(pl.col(FACTOR_ID).is_not_null())
    return full, {
        "grid_rows": full.height,
        "available_rows": valid.height,
        "available_dates": valid["date"].n_unique(),
        "available_symbols": valid["symbol"].n_unique(),
        "minimum_peers": int(full["_peer_count"].min() or 0),
        "median_peers": float(full["_peer_count"].median() or 0.0),
        "maximum_peers": int(full["_peer_count"].max() or 0),
    }


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    symbols = sorted(panel["symbol"].unique().to_list())
    flags, flag_diag = quarterly_flags(symbols)
    factor, factor_diag = industry_breadth(flags)
    panel = panel.join(
        base_scores.select("date", "symbol", "static13_cq"),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(factor, on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r717_base_num"),
        base_den.alias("_r717_base_den"),
        (base_num / base_den * 100.0).alias("_r717_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r717_base_check") - pl.col("static13_cq")).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R717 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r652._directional_percentile_expr(FACTOR_ID, "high").cast(pl.Float64).alias(RAW_RANK_FIELD)
    ).with_columns(
        r664._composite_score_expr(
            numerator=pl.col("_r717_base_num"),
            denominator=pl.col("_r717_base_den"),
            candidate_rank=pl.col(RAW_RANK_FIELD),
            candidate_weight=0.05,
        ).alias(CANDIDATE)
    )
    score_frame = scored.select("date", "symbol", "static13_cq", CANDIDATE).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [CANDIDATE])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            CANDIDATE: baseline.r630.array_digest(item.market_data.fields[CANDIDATE]),
        }
    loaded["prepared_by_window"] = prepared
    loaded["score_binding"] = bindings
    loaded["panel"] = score_frame
    diagnostics.update(
        {
            "quarterly_flags": flag_diag,
            "industry_breadth": factor_diag,
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": float(scored.select(pl.col(FACTOR_ID).is_not_null().mean()).item()),
        }
    )
    return loaded, diagnostics


def _module():
    m = r711._private_round(sys.modules[__name__])
    m.CANDIDATE = CANDIDATE
    m.engine.FACTOR_ID, m.engine.FACTOR_DIRECTION = FACTOR_ID, "high"
    m.engine.SCORE_FIELD, m.engine.BASELINE_SCORE_FIELD = CANDIDATE, m.CONTROL
    m.engine.RAW_RANK_FIELD = RAW_RANK_FIELD
    m.engine.CANDIDATE_VARIANT = CANDIDATE
    m.engine.VARIANTS = (m.CONTROL, CANDIDATE)
    m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = m.CONTROL
    return m


def run_rows(m) -> list[dict[str, Any]]:
    rows = m.run_rows()
    if len(rows) != 24 or {r["variant"] for r in rows} != {m.CONTROL, CANDIDATE}:
        raise RuntimeError("R717 run grid must contain 24 paths")
    return rows


def formal_runs(loaded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    benchmark = baseline.r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    m = _module()
    output = {}
    for row in run_rows(m):
        arm, binding = m.execution(loaded, row)
        run = arm._formal_run(loaded, row, binding)
        profile = baseline.r708.aligned_profile(run, loaded["hs300"])
        run["metrics"] = {
            "excess_hs300_annual": profile["annualized_excess"],
            "excess_sharpe": profile["excess_sharpe"],
        }
        run["stats"].update(
            total_return=profile["total_return"],
            annual_return=profile["annualized_return"],
            max_drawdown=profile["max_drawdown"],
        )
        run["profile"] = profile
        output[f"{row['variant']}|{row['window']}|{row['cost']}"] = run
    return output


def analyse(runs: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[tuple[str, bytes]], Any]:
    m = _module()
    point = m.engine.aggregate_fold_point(runs)
    selection = m.adapter.select_candidate_increment(point)
    validation = m.engine.validation_confirmation(selection, runs)
    adapter = baseline.r708.history._private_adapter()
    adapter.PREFIX, adapter.VARIANTS = PREFIX, m.engine.VARIANTS
    adapter.engine, adapter.selection_protocol = m.engine, m.selection_protocol
    receipt, attachments = adapter._analysis(runs, selection)
    public = []
    for row in run_rows(m):
        run = runs[f"{row['variant']}|{row['window']}|{row['cost']}"]
        public.append(
            {
                **row,
                **{k: run[k] for k in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence", "profile")},
                "curve_sha256": baseline.r710.runtime.canonical_sha256(run["curve"]),
                "trades_sha256": baseline.r710.runtime.canonical_sha256(run["trades"]),
            }
        )
    return {
        "selection": selection,
        "validation_confirmation": validation,
        "standard_validation": receipt,
        "runs": public,
    }, attachments, m


def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    m = _module()
    configs = [m.config_digest(loaded, row) for row in run_rows(m)]
    plan = baseline._verified_template()
    plan.update(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=baseline.sha256(ROOT / RUNNER),
        input_hashes={
            **baseline._data_hashes(),
            **baseline._code_hashes(),
            "r717_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r717_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r717_industry_profit_breadth.py"),
            "r717_plan_sha256": baseline.sha256(ROOT / PLAN),
            "income_part_sha256": baseline.sha256(INCOME),
            "industry_history_sha256": baseline.sha256(INDUSTRY),
            "r714_preregistration_sha256": baseline.r710.runtime.verify_sidecar(baseline.PREREG),
            "r714_result_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
            ),
        },
        question="同行单季营业利润同比改善的企业占比，能否在 R714 当前对照上提高成本后收益？",
        hypothesis="更多同行盈利改善可能代表行业景气扩散，高向 0.05 应改善训练三折平均年化超额和复合收益。",
        parameters={
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {
                "r714_result": baseline.r710.runtime.verify_sidecar(
                    baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
                )
            },
            "control_variant": m.CONTROL,
            "candidate_binding": {**m.engine.candidate_spec(), "formula": FORMULA},
            "windows": baseline.r710.runtime.ALL_WINDOWS,
            "run_budget": {"new": 24, "reuse": 0, "runs": run_rows(m)},
            "execution_config_sha256": configs,
            "score_diagnostics": diagnostics,
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
            "prepared_matrix_binding": {"windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"]},
            "runtime_code_binding": loaded["current_runtime_binding"],
            "selection_protocol": m.selection_protocol(),
            "standard_validation": m.adapter.VALIDATION,
            "bootstrap": baseline._verified_template()["parameters"]["bootstrap"],
        },
        gates={"known_limits": LIMITS, "selection": m.selection_protocol(), "formal_chain": {"new_runs": 24, "reuse": 0}, "active_version": None},
        falsification_checks=["训练两项增量未同时为正则不入选。", "同行数不足、时点不明或共同披露期限前不得使用。"],
        output_policy=baseline.r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = ["# R717 行业盈利改善广度 A1", "", FORMULA, "", f"训练平均年化超额差 {point['mean_incremental_excess_annual']:+.4%}，复合收益差 {point['compounded_incremental_return']:+.4%}。", "", "|组合|窗口|成本|年化|年化超额|最大回撤|Sharpe|", "|---|---|---|---:|---:|---:|---:|"]
    for row in metrics["runs"]:
        p = row["profile"]
        lines.append(f"|{row['variant']}|{row['window']}|{row['cost']}|{p['annualized_return']:.2%}|{p['annualized_excess']:.2%}|{p['max_drawdown']:.2%}|{p['sharpe']:.2f}|")
    lines.extend(["", "## 限制", "", *["- " + x for x in LIMITS], ""])
    return "\n".join(lines)


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    runs = formal_runs(loaded)
    metrics, attachments, _ = analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 24,
            "active_version": None,
            "selected_variant": metrics["selection"]["selected_variant"],
            "validation_confirmed": metrics["validation_confirmation"]["validation_confirmed"],
        },
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["A1 是行业景气扩散假设，不按结果扩展方向、权重或状态网格。"],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(json.dumps({"runs": 24, "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]), "coverage": diagnostics["factor_coverage_full"], "quarterly": diagnostics["quarterly_flags"], "breadth": diagnostics["industry_breadth"]}, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        raw = (json.dumps(preregistration_payload(loaded, diagnostics), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R717 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
