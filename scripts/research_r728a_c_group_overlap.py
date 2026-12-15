#!/usr/bin/env python3
"""R728: overlap checks for C1 and C3 against existing C-group and core factors."""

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

RESEARCH_ID = "R728A"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r728a_c_group_overlap"
RUNNER = "scripts/research_r728a_c_group_overlap.py"
PLAN = "docs/research-audits/2026-12-16-r728a-c-group-overlap-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r728a_c_group_overlap_preregistration.json"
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
    import research_r726_analyst_margin_divergence as c1
    import research_r727_analyst_price_lag as c3

    from app.factor_research.extended_parameter_data import load_existing_ext_factors

    base_panel, _, _ = r715._base_frame()
    c1_loaded, c1_diag = c1.build_scores()
    c3_loaded, c3_diag = c3.build_scores()
    factors = (
        c1_loaded["panel"].select("date", "symbol", pl.col("static13_cq_analyst_margin_divergence_high_w0p05").alias("c1"))
        .join(
            c3_loaded["panel"].select("date", "symbol", pl.col("static13_cq_analyst_price_lag_high_w0p05").alias("c3")),
            on=["date", "symbol"], how="inner", validate="1:1",
        )
    )
    panel = base_panel.join(factors, on=["date", "symbol"], how="left", validate="1:1")
    industry = load_existing_ext_factors(
        ROOT / "data",
        {"industry_mom_20d": "industry_mom_20d", "industry_mom_60d": "industry_mom_60d", "industry_rps_20d": "industry_rps_20d"},
    )
    panel = panel.join(industry, on=["date", "symbol"], how="left", validate="1:1")
    targets = ["c1", "c3", "_r657_rank_cash_quality_residual", "industry_mom_20d", "industry_mom_60d", "industry_rps_20d"]
    comparisons = {}
    for window in WINDOWS:
        start, end = baseline.r710.runtime.ALL_WINDOWS[window]["start"], baseline.r710.runtime.ALL_WINDOWS[window]["end"]
        comparisons[window] = {
            target: _daily_corr(panel, "c1", target, start, end) for target in targets
        }
        comparisons[window]["c3_vs_c1"] = _daily_corr(panel, "c3", "c1", start, end)
    return {"coverage": {"c1": c1_diag, "c3": c3_diag}, "correlations": comparisons, "note": "C1/C3 overlap only; no new return conclusion."}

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
            "r718_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r718_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r726_result_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.r710.PREREG.with_name("r726_analyst_margin_divergence_result.json")
            ),
        },
        question="C1 和 C3 是否与彼此、行业动量、融资流量和核心因子高度重叠？",
        hypothesis="高相关或高排名重合说明同一机制，低相关只提供继续研究的线索。",
        parameters={
            "plan": PLAN,
            "source_results": {
                "r717_result": baseline.r710.runtime.verify_sidecar(
                    baseline.r710.PREREG.with_name("r726_analyst_margin_divergence_result.json")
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
        raise ValueError("R728A binding drift")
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
                "# R718 A1 与现有因子重叠",
                "",
                "C1/C3 与现金质量残差的全期日均相关为 "
                + str(round(metrics["correlations"]["full"]["_r657_rank_cash_quality_residual"]["mean"], 4)),
                "C1/C3 与行业动量和彼此的相关需结合真实回测解释；不产生新收益结论。",
                "",
            ]
        ),
        operation=PREFIX + "_published",
    )
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
