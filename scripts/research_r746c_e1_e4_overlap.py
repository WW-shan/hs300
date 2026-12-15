#!/usr/bin/env python3
"""R746C: overlap checks for frozen E1 and E4 factors."""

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

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r744_profit_price_reaction_divergence as r744  # noqa: E402
import research_r745_profit_industry_lag as r745  # noqa: E402

RESEARCH_ID = "R746C"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r746c_e1_e4_overlap"
RUNNER = "scripts/research_r746c_e1_e4_overlap.py"
PLAN = "docs/research-audits/2026-12-16-r746-e1-e4-overlap-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r746c_e1_e4_overlap_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
WINDOWS = ("train", "validation", "recent", "full")


def _daily_corr(frame: pl.DataFrame, left: str, right: str, start, end) -> dict[str, Any]:
    values = frame.filter(
        pl.col("date").is_between(start, end)
        & pl.col(left).is_not_null()
        & pl.col(right).is_not_null()
    )
    if values.is_empty():
        return {"n_dates": 0, "mean": None, "mean_abs": None, "max_abs": None}
    daily = values.group_by("date").agg(
        pl.corr(left, right, method="spearman").alias("corr"),
        pl.len().alias("n"),
    ).filter(pl.col("n") >= 30)
    if daily.is_empty():
        return {"n_dates": 0, "mean": None, "mean_abs": None, "max_abs": None}
    corr = daily["corr"].drop_nulls()
    return {
        "n_dates": corr.len(),
        "mean": float(corr.mean()),
        "mean_abs": float(corr.abs().mean()),
        "max_abs": float(corr.abs().max()),
    }


def r715_base_frame():
    import research_r715_core_factor_ablation as r715

    panel, _, diagnostics = r715._base_frame()
    return panel, diagnostics, None


def overlap() -> dict[str, Any]:
    import research_r715_core_factor_ablation as r715
    from app.factor_research.extended_parameter_data import load_existing_ext_factors
    base_panel, _, base_diagnostics = r715._base_frame()
    e1_loaded, e1_diag = r744.build_scores()
    e4_loaded, e4_diag = r745.build_scores()
    e1 = e1_loaded["panel"].select("date", "symbol", pl.col("static13_cq_profit_price_reaction_divergence_high_w0p05").alias("e1"))
    e4 = e4_loaded["panel"].select("date", "symbol", pl.col("static13_cq_profit_industry_lag_high_w0p05").alias("e4"))
    panel = base_panel.join(e1, on=["date", "symbol"], how="left", validate="1:1").join(e4, on=["date", "symbol"], how="left", validate="1:1")
    industry = load_existing_ext_factors(ROOT / "data", {"industry_mom_20d": "industry_mom_20d", "stock_rel_industry_20d": "stock_rel_industry_20d"})
    panel = panel.join(industry, on=["date", "symbol"], how="left", validate="1:1")
    core_columns = [column for column in panel.columns if column.startswith("_r635_core_rank_")]
    targets = [*core_columns, "_r657_rank_cash_quality_residual", "industry_mom_20d", "stock_rel_industry_20d"]
    comparisons = {}
    for window in WINDOWS:
        start, end = baseline.r710.runtime.ALL_WINDOWS[window]["start"], baseline.r710.runtime.ALL_WINDOWS[window]["end"]
        comparisons[window] = {
            left: {right: _daily_corr(panel, left, right, start, end) for right in ["e1", "e4", *targets] if right != left}
            for left in ("e1", "e4")
        }
    core_rank = panel.select("date", "symbol", pl.mean_horizontal([pl.col(column) for column in core_columns]).alias("_r746c_core_rank"))
    panel = panel.join(core_rank, on=["date", "symbol"], how="left", validate="1:1")
    overlaps = []
    for window in WINDOWS:
        start, end = baseline.r710.runtime.ALL_WINDOWS[window]["start"], baseline.r710.runtime.ALL_WINDOWS[window]["end"]
        scoped = panel.filter(pl.col("date").is_between(start, end))
        for left, right in (("e1", "e4"), ("e1", "_r746c_core_rank"), ("e4", "_r746c_core_rank")):
            valid = scoped.filter(pl.col(left).is_not_null() & pl.col(right).is_not_null())
            a = valid.with_columns(pl.col(left).rank("average", descending=True).over("date").alias("_a")).filter(pl.col("_a") <= 20).select("date", "symbol")
            b = valid.with_columns(pl.col(right).rank("average", descending=True).over("date").alias("_b")).filter(pl.col("_b") <= 20).select("date", "symbol")
            overlaps.append({"window": window, "left": left, "right": right, "left_top20": a.height, "right_top20": b.height, "overlap": a.join(b, on=["date", "symbol"], how="inner").height})
    return {"coverage": {"e1": e1_diag, "e4": e4_diag}, "correlations": comparisons, "top20_overlap": overlaps, "note": "相关性和排名重合只说明信息重叠，不产生新收益结论。"}

def preregistration_payload() -> dict[str, Any]:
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
            "r746c_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r746c_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r744_result_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.r710.PREREG.with_name("r744_profit_price_reaction_divergence_result.json")
            ),
        },
        question="E1 和 E4 是否与核心、现金质量、行业及彼此高度重叠？",
        hypothesis="高相关或高排名重合说明同一机制，低相关只提供继续研究的线索。",
        parameters={
            "plan": PLAN,
            "source_results": {
                "r717_result": baseline.r710.runtime.verify_sidecar(
                    baseline.r710.PREREG.with_name("r744_profit_price_reaction_divergence_result.json")
                )
            },
            "windows": list(WINDOWS),
            "run_budget": {"new": 0, "reuse": 0, "runs": []},
            "standard_validation": {
                "schema_version": 1,
                "suite_version": "v1",
                "gbm": {"status": "not_applicable", "required": False, "reason": "derived overlap analysis"},
                "parameter_mc": {"status": "not_applicable", "required": False, "reason": "no new parameter search"},
                "artifacts": [],
            },
            "bootstrap": baseline._verified_template()["parameters"]["bootstrap"],
        },
        gates={"known_limits": ["只做相关与覆盖，不产生新收益结论。"], "active_version": None},
        falsification_checks=["相关系数高只说明重复暴露，不能单独据此删因子。"],
        output_policy=baseline.r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps({"status": "defined", "windows": list(WINDOWS)}))
        return
    if args.freeze_preregistration:
        raw = (json.dumps(preregistration_payload(), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload()
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R746C binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    metrics = overlap()
    metrics["design"] = frozen["parameters"]
    metrics["standard_validation"] = frozen["parameters"]["standard_validation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={"new_formal_run_count": 0, "reuse": 0, "active_version": None},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=["相关性只说明信息重合，不替代组合收益回测。"],
        negative_knowledge=["低相关不等于独立 alpha；高相关不等于因子无用。"],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    publication = baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown="\n".join(
            [
                "# R746C E1/E4 与现有因子重叠",
                "",
                "A1 与现金质量残差的全期日均相关为 "
                + str(round(metrics["correlations"]["full"]["e1"]["_r657_rank_cash_quality_residual"]["mean"], 4)),
                "Top20 原始排名重合需结合行业覆盖和实际策略入口解释；不产生新收益结论。",
                "",
            ]
        ),
        operation=PREFIX + "_published",
    )
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
