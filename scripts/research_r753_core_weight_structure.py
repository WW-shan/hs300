#!/usr/bin/env python3
"""R753 compares two fixed, train-derived core weight structures on R714."""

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
import research_r654_high_return_residual_composition as r654  # noqa: E402
import research_r664_factor_reuse as r664  # noqa: E402
import research_r710_opening_retest as r710  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R753"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r753_core_weight_structure"
RUNNER = "scripts/research_r753_core_weight_structure.py"
PLAN = "docs/research-audits/2026-12-17-r753-core-weight-structure-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r753_core_weight_structure_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
BASELINE_FIELD = "static13_cq"
WEIGHT = 0.25
HIGH_WEIGHT = 1.10
LOW_WEIGHT = 0.80
LIMITS = [
    "固定 R630 的 283 只股票；训练三折结果被用于固定权重方案，验证期、近期和全期不得回选。",
    "权重只改变核心因子在有效核心中的相对权重，现金质量仍按 0.25 对加权核心残差化；不是孤立因果效应。",
    "高权重只提升 R715 训练平均剔除差为正的一项，低权重只降低两项最负项；不扩展随机权重网格。",
    "只做本地历史诊断，不激活组合、不生成订单或定时任务。",
]


def _core_columns() -> tuple[str, ...]:
    directions = r654._r644()._r578().FACTOR_DIRECTIONS
    return tuple(f"_r635_core_rank_{factor_id}" for factor_id in sorted(directions))


def _weight_schemes() -> tuple[dict[str, Any], ...]:
    columns = _core_columns()
    by_factor = {c.removeprefix("_r635_core_rank_"): c for c in columns}
    low = by_factor["ext_alt_hs300_holder_top10_share_chg_qoq"]
    high = (
        by_factor["ext_alt_hs300_holder_top10_share_chg_yoy"],
        by_factor["ext_alt_hs300_vol_of_vol_60d_low"],
    )
    return (
        {"variant": "baseline", "field": BASELINE_FIELD, "weights": {c: 1.0 for c in columns}},
        {
            "variant": "two_train_positive_high",
            "field": "r753_two_train_positive_high",
            "weights": {c: (HIGH_WEIGHT if c in high else 1.0) for c in columns},
        },
        {
            "variant": "holder_qoq_low_only",
            "field": "r753_holder_qoq_low_only",
            "weights": {c: (LOW_WEIGHT if c == low else 1.0) for c in columns},
        },
    )


def _weighted_core(
    frame: pl.DataFrame, weights: dict[str, float], field: str
) -> tuple[pl.DataFrame, dict[str, Any]]:
    numerator = pl.sum_horizontal(
        [
            pl.when(pl.col(column).is_not_null() & pl.col(column).is_finite())
            .then(pl.col(column) * weight)
            .otherwise(0.0)
            for column, weight in weights.items()
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(pl.col(column).is_not_null() & pl.col(column).is_finite())
            .then(weight)
            .otherwise(0.0)
            for column, weight in weights.items()
        ]
    )
    work = frame.with_columns(
        numerator.alias("_r753_core_num"),
        denominator.alias("_r753_core_den"),
        pl.when(denominator > 0.0)
        .then(numerator / denominator * 100.0)
        .otherwise(None)
        .alias("core_score"),
    )
    raw_rank = "_r654_rank_cash_quality_raw"
    work, diagnostics = r652._residualize_rank_against_core(
        work,
        raw_rank,
        f"_{field}_cash_raw",
        f"_{field}_cash_residual",
    )
    residual = f"_{field}_cash_residual"
    score = r664._composite_score_expr(
        numerator=pl.col("_r753_core_num")
        + pl.when(pl.col(residual).is_not_null()).then(WEIGHT * pl.col(residual)).otherwise(0.0),
        denominator=pl.col("_r753_core_den")
        + pl.when(pl.col(residual).is_not_null()).then(WEIGHT).otherwise(0.0),
    )
    return work.with_columns(score.alias(field)).sort("date", "symbol"), r715._ordered_diagnostics(diagnostics)


def _prepare_loaded(score_frame: pl.DataFrame, data: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    r630 = baseline.r630
    originals = dict(data["prepared_by_window"])
    for fold in r654._folds():
        originals[fold["id"]] = r654._r644()._r578()._prepare(
            data["runtime_fixed"], data["service"], data["panel"], fold["start"], fold["end"]
        )
    p5 = data["p5"]
    prepared, previews, bindings = {}, {}, {}
    for window, original in originals.items():
        item = p5._extend_prepared_with_panel(original, score_frame, fields)
        prepared[window] = item
        previews[window] = r630._prepared_preview(item)
        bindings[window] = {
            field: r630.array_digest(item.market_data.fields[field]) for field in fields
        }
    return {
        **data,
        "root": ROOT,
        "panel": score_frame,
        "prepared_by_window": prepared,
        "prepared_matrix": previews,
        "score_binding": bindings,
        "current_runtime_binding": _runtime_binding(data),
    }


def _runtime_binding(data: dict[str, Any]) -> dict[str, Any]:
    from tivelo_backtest.legacy import simulator

    current = r710.runtime.runtime_version()
    implementation = Path(simulator.__file__).resolve()
    return dict(
        files=current["code_files"],
        required_files=[
            "backtest/engine.py",
            "backtest/strategy.py",
            "backtest/matrix.py",
            "strategy/engine.py",
            "strategy/scoring.py",
        ],
        score_weight_implementation={
            "path": r710.runtime.SCORE_WEIGHT_IMPLEMENTATION,
            "sha256": r710.runtime.sha256(implementation),
        },
        **{
            key: current[key]
            for key in ("code_sha256", "application", "python", "polars", "numpy")
        },
    )


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    data = baseline.base()
    work, _ = baseline._work_panel(old=False)
    r632 = r654._r644()._r632b()
    original = r632.build_work_panel
    try:
        r632.build_work_panel = lambda *args, **kwargs: (work, {})
        panel, _ = r654._build_injection_panel(data["panel"], data["candidate_panel"], data["universe"])
    finally:
        r632.build_work_panel = original
    panel = panel.with_columns(
        pl.col("_r654_rank_ep_raw").cast(pl.Float64).alias("_r657_rank_ep_raw"),
        pl.col("_r654_rank_cash_quality_raw").cast(pl.Float64).alias("_r657_rank_cash_quality_raw"),
    )
    base_scores, _ = baseline._score_panel(work)
    panel = panel.join(
        base_scores.select("date", "symbol", BASELINE_FIELD),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    scored = panel
    diagnostics: dict[str, Any] = {}
    for scheme in _weight_schemes():
        if scheme["variant"] == "baseline":
            continue
        scored, diag = _weighted_core(scored, scheme["weights"], scheme["field"])
        diagnostics[scheme["variant"]] = diag
    baseline_check, _ = _weighted_core(
        scored, {c: 1.0 for c in _core_columns()}, "_r753_baseline_check"
    )
    max_diff = float(
        baseline_check.select(
            (pl.col("_r753_baseline_check") - pl.col(BASELINE_FIELD)).abs().max()
        ).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R753 baseline reconstruction mismatch: {max_diff}")
    fields = [BASELINE_FIELD, *[s["field"] for s in _weight_schemes() if s["variant"] != "baseline"]]
    score_frame = scored.select("date", "symbol", *fields).sort(["date", "symbol"])
    loaded = _prepare_loaded(score_frame, data, fields)
    expected = json.loads((ROOT / baseline.PREREG).read_bytes())["parameters"]["prepared_matrix_binding"]["score_binding"]
    for window in loaded["score_binding"]:
        if loaded["score_binding"][window][BASELINE_FIELD] != expected[window][BASELINE_FIELD]:
            raise RuntimeError(f"R753 baseline differs from R714 in {window}")
    diagnostics.update({
        "core_columns": list(_core_columns()),
        "weight_schemes": [
            {"variant": s["variant"], "weights": s["weights"]}
            for s in _weight_schemes()
        ],
        "baseline_reconstruction_max_abs_diff": max_diff,
        "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        "weighted_core_non_null": {
            field: int(scored[field].is_not_null().sum()) for field in fields[1:]
        },
    })
    return loaded, diagnostics


def run_rows() -> list[dict[str, str]]:
    rows = []
    for scheme in _weight_schemes():
        for base_row in baseline.formal_rows():
            key, row = base_row
            if key == "control":
                rows.append({**row, "variant": scheme["variant"], "field": scheme["field"]})
    if len(rows) != 36 or len({(r["variant"], r["window"], r["cost"]) for r in rows}) != 36:
        raise RuntimeError("R753 run grid must contain 3 variants over 12 paths")
    return rows


def _adapter(variant: str, field: str) -> tuple[Any, Any]:
    adapter = baseline.r708.history._private_adapter()
    engine = adapter.engine
    engine.RESEARCH_ID = RESEARCH_ID
    engine.VARIANTS = (variant,)
    engine.CANDIDATE_VARIANT = variant
    engine.CONTROL_VARIANT = "__r753_none__"
    engine.SCORE_FIELD = field
    engine.BASELINE_SCORE_FIELD = field
    adapter.engine = engine
    adapter.VARIANTS = (variant,)
    return adapter, engine


def _config_digest(loaded: dict[str, Any], engine: Any, row: dict[str, str]) -> str:
    from app.backtest.evidence import json_digest

    config = engine._config_for(loaded, row["variant"], row["window"], row["cost"])
    strategy = loaded["service"].strategy_engine.get(config.strategy_id)
    effective = loaded["service"]._config_to_dict(config)
    effective["params"] = loaded["service"]._normalize_params(config.params, strategy)
    return json_digest(effective)


def formal_runs(loaded: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    benchmark = r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    output = {}
    for row in run_rows():
        _, engine = _adapter(row["variant"], row["field"])
        binding = {
            "config": engine._config_for(loaded, row["variant"], row["window"], row["cost"]),
            "prepared": loaded["prepared_by_window"][row["window"]],
            "score_binding": loaded["score_binding"][row["window"]],
        }
        run = engine._formal_run(loaded, row, binding)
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
        run["source"] = f"R753 {row['variant']}"
        output[(row["variant"], row["window"], row["cost"])] = run
    if len(output) != 36:
        raise RuntimeError("R753 formal run grid incomplete")
    return output


def analyse(runs: dict[tuple[str, str, str], dict[str, Any]]) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    base = {
        (window, cost): runs[("baseline", window, cost)]
        for window in {r["window"] for r in run_rows()}
        for cost in {r["cost"] for r in run_rows() if r["window"] == window}
    }
    comparisons, details_all = [], []
    for scheme in _weight_schemes()[1:]:
        rows = []
        for row in [r for r in run_rows() if r["variant"] == scheme["variant"]]:
            current = runs[(scheme["variant"], row["window"], row["cost"])]
            control = base[(row["window"], row["cost"])]
            rows.append({
                "window": row["window"],
                "cost": row["cost"],
                "delta": r710.profile_delta(control["profile"], current["profile"]),
                "trade_changes": r710.trade_changes(current, control["trades"], current["trades"])[0],
            })
            details_all.extend(r710.trade_changes(current, control["trades"], current["trades"])[1])
        comparisons.append({"variant": scheme["variant"], "kind": "fixed_weight", "rows": rows})
    return {
        "baseline": [{"window": k[0], "cost": k[1], "profile": v["profile"]} for k, v in base.items()],
        "comparisons": comparisons,
    }, [(PREFIX + "_trade_changes.csv", r710.trade_csv(details_all))]


def standard_validation() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {"status": "not_applicable", "required": False, "reason": "fixed historical weight structure"},
        "parameter_mc": {"status": "fixed_frozen", "reason": "three fixed weight structures; no parameter search or selection"},
        "artifacts": [],
    }


def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    configs = [
        {"variant": row["variant"], "window": row["window"], "cost": row["cost"], "config_sha256": _config_digest(loaded, _adapter(row["variant"], row["field"])[1], row)}
        for row in run_rows()
    ]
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
            "r753_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r753_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r753_core_weight_structure.py"),
            "r753_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r715_result_sha256": baseline.r710.runtime.verify_sidecar(
                ROOT / "data/factor_research/research/r715_core_factor_ablation_result.json"
            ),
            "r714_preregistration_sha256": baseline.r710.runtime.verify_sidecar(baseline.PREREG),
            "r714_result_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
            ),
        },
        question="在 R714 当前对照内，是否可以用训练贡献固定的少量核心权重结构改善成本后收益？",
        hypothesis="R715 训练平均剔除差最负的两项核心适度增权，以及训练剔除后改善的单一核心适度降权，可能改善核心组合收益；不按验证或全期结果调权。",
        parameters={
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {
                "r714_result": baseline.r710.runtime.verify_sidecar(
                    baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
                )
            },
            "control_variant": "baseline",
            "candidate_binding": {
                scheme["variant"]: {
                    "score_field": scheme["field"],
                    "weights": scheme["weights"],
                }
                for scheme in _weight_schemes()
                if scheme["variant"] != "baseline"
            },
            "windows": baseline.r710.runtime.ALL_WINDOWS,
            "run_budget": {"new": 36, "reuse": 0, "runs": run_rows()},
            "execution_config_sha256": configs,
            "score_diagnostics": diagnostics,
            "score_fingerprint": diagnostics["score_fingerprint"],
            "prepared_matrix_binding": {
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": loaded["current_runtime_binding"],
            "selection_protocol": {
                "scope": "train_f1_f2_f3_2x_delta_vs_baseline",
                "candidate_order": ["two_train_positive_high", "holder_qoq_low_only"],
                "validation_used_for_selection": False,
                "recent_used_for_selection": False,
                "weights_frozen_before_return": True,
                "no_grid_search": True,
            },
            "standard_validation": standard_validation(),
            "bootstrap": baseline._verified_template()["parameters"]["bootstrap"],
        },
        gates={
            "known_limits": LIMITS,
            "formal_chain": {"new_runs": 36, "reuse": 0},
            "active_version": None,
            "selection": {"no_grid_search": True, "train_evidence_only": True},
        },
        falsification_checks=[
            "权重方案仅来自 R715 训练贡献，验证期、近期和全期不参与方案选择。",
            "基准必须能由 13 项核心等权及现金质量残差重建。",
            "不因全期或验证结果事后修改权重或增加方案。",
        ],
        output_policy=baseline.r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def report(metrics: dict[str, Any]) -> str:
    lines = ["# R753 核心因子权重结构", "", "固定 R714 当前对照与两个训练贡献推导的权重结构；共 36 条正式路径，不按验证或全期回选。", "", "|方案|窗口|成本|年化差|超额差|回撤差|Sharpe差|", "|---|---|---|---:|---:|---:|---:|"]
    for item in metrics["comparisons"]:
        for row in item["rows"]:
            d = row["delta"]
            lines.append(f"|{item['variant']}|{row['window']}|{row['cost']}|{d['annualized_return']:+.2%}|{d['annualized_excess']:+.2%}|{d['max_drawdown']:+.2%}|{d['sharpe']:+.2f}|")
    lines.extend(["", "## 限制", "", *["- " + x for x in LIMITS], ""])
    return "\n".join(lines)


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    runs = formal_runs(loaded)
    metrics, attachments = analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    metrics["runs"] = [
        {
            **row,
            **{key: runs[(row["variant"], row["window"], row["cost"])][key] for key in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence", "profile")},
            "curve_sha256": baseline.r710.runtime.canonical_sha256(runs[(row["variant"], row["window"], row["cost"])]["curve"]),
            "trades_sha256": baseline.r710.runtime.canonical_sha256(runs[(row["variant"], row["window"], row["cost"])]["trades"]),
        }
        for row in run_rows()
    ]
    metrics["standard_validation"] = standard_validation()
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={"new_formal_run_count": 36, "active_version": None, "selection": None},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["权重方案来自训练贡献，结果不自动调权或删除因子；不追加权重网格。"],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data", preregistration_path=PREREG, result=result, markdown=report(metrics),
        operation=PREFIX + "_published", attachments=attachments,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(json.dumps({"variants": 3, "runs": len(run_rows()), "score_fingerprint": diagnostics["score_fingerprint"]}, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        payload = preregistration_payload(loaded, diagnostics)
        raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R753 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
