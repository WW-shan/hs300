#!/usr/bin/env python3
"""R718: overlap and coverage checks for the frozen R717 A1 factor."""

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
import research_r717_industry_profit_breadth as r717  # noqa: E402

RESEARCH_ID = "R718"
RESEARCH_TYPE = "derived_analysis_only"
PREFIX = "r718_industry_breadth_overlap"
RUNNER = "scripts/research_r718_industry_breadth_overlap.py"
PLAN = "docs/research-audits/2026-12-15-r718-industry-breadth-overlap-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r718_industry_breadth_overlap_preregistration.json"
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
    base_panel, base_diagnostics, _ = r715_base_frame()
    r717_loaded, r717_diagnostics = r717.build_scores()
    a1 = r717_loaded["panel"].select(
        "date", "symbol", pl.col(r717.CANDIDATE).alias(r717.FACTOR_ID)
    )
    panel = base_panel.join(a1, on=["date", "symbol"], how="left", validate="1:1")
    comparisons: dict[str, Any] = {}
    core_columns = [
        column for column in panel.columns if column.startswith("_r635_core_rank_")
    ]
    targets = [*core_columns, "_r657_rank_cash_quality_residual"]
    for column in ("industry_mom_20d", "industry_mom_60d", "industry_rps_20d"):
        if column in panel.columns:
            targets.append(column)
    for window in WINDOWS:
        start, end = baseline.r710.runtime.ALL_WINDOWS[window]["start"], baseline.r710.runtime.ALL_WINDOWS[window]["end"]
        comparisons[window] = {
            target: _daily_corr(panel, r717.FACTOR_ID, target, start, end)
            for target in targets
        }
    return {
        "coverage": r717_diagnostics,
        "correlations": comparisons,
        "base_diagnostics_keys": sorted(base_diagnostics),
        "note": "相关性只说明横截面信息重合，不证明独立收益或交易影响。",
    }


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
            "r717_result_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.r710.PREREG.with_name("r717_industry_profit_breadth_result.json")
            ),
        },
        question="A1 是否与 R714 核心、现金质量和现有行业动量高度重叠？",
        hypothesis="高相关或高排名重合说明同一机制，低相关只提供继续研究的线索。",
        parameters={
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {
                "r717_result": baseline.r710.runtime.verify_sidecar(
                    baseline.r710.PREREG.with_name("r717_industry_profit_breadth_result.json")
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
        raise ValueError("R718 binding drift")
    print(RESEARCH_ID, digest, "preflight pass")


if __name__ == "__main__":
    main()
