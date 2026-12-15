#!/usr/bin/env python3
"""R715 measures core-factor and cash-quality components on the R714 benchmark."""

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
import research_r657a_k6_cash_quality as r657  # noqa: E402
import research_r664_factor_reuse as r664  # noqa: E402
import research_r710_opening_retest as r710  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402

RESEARCH_ID = "R715"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r715_core_factor_ablation"
RUNNER = "scripts/research_r715_core_factor_ablation.py"
PLAN = "docs/research-audits/2026-12-15-r715-core-ablation-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r715_core_factor_ablation_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
BASELINE_FIELD = "static13_cq"
WEIGHT = 0.25
LIMITS = [
    "固定 R630 的 283 只股票，存在幸存者、重复选择和财务修订偏差；验证期已反复使用。",
    "逐项剔除改变核心分母和现金质量对核心的残差，所得差值是该完整流程的边际结果，不能解释成孤立因子系数。",
    "现金质量原始值为 ocf_ni 减 accrual；成分试验保持相同的 0.25 残差权重，不增加新权重网格。",
    "只做本地历史诊断，不选择赢家、不自动调权、不修改观察版本、不激活组合。",
]


def _core_columns() -> tuple[str, ...]:
    directions = r654._r644()._r578().FACTOR_DIRECTIONS
    return tuple(f"_r635_core_rank_{factor_id}" for factor_id in sorted(directions))


def _variant_specs() -> tuple[dict[str, str], ...]:
    rows = [{"variant": "baseline", "field": BASELINE_FIELD, "kind": "baseline", "target": "all"}]
    for column in _core_columns():
        factor = column.removeprefix("_r635_core_rank_")
        rows.append(
            {
                "variant": f"drop__{factor}",
                "field": f"r715_drop__{factor}",
                "kind": "drop_core",
                "target": factor,
            }
        )
    rows.extend(
        [
            {
                "variant": "cash_quality_off",
                "field": "r715_cash_quality_off",
                "kind": "cash_quality_off",
                "target": "cash_quality",
            },
            {
                "variant": "ocf_ni_residual_w0p25",
                "field": "r715_ocf_ni_residual_w0p25",
                "kind": "cash_component",
                "target": "ocf_ni",
            },
            {
                "variant": "accrual_low_residual_w0p25",
                "field": "r715_accrual_low_residual_w0p25",
                "kind": "cash_component",
                "target": "accrual",
            },
        ]
    )
    return tuple(rows)


def _base_frame() -> tuple[pl.DataFrame, dict[str, Any], dict[str, Any]]:
    data = baseline.base()
    work, _ = baseline._work_panel(old=False)
    r632 = r654._r644()._r632b()
    original = r632.build_work_panel
    try:
        r632.build_work_panel = lambda *args, **kwargs: (work, {})
        panel, _ = r654._build_injection_panel(
            data["panel"], data["candidate_panel"], data["universe"]
        )
    finally:
        r632.build_work_panel = original
    panel = panel.with_columns(
        pl.col("_r654_rank_ep_raw").cast(pl.Float64).alias("_r657_rank_ep_raw"),
        pl.col("_r654_rank_cash_quality_raw")
        .cast(pl.Float64)
        .alias("_r657_rank_cash_quality_raw"),
    )
    panel, cash_diagnostics = r657.materialize_cash_quality_scores(panel)
    cash_diagnostics = _ordered_diagnostics(cash_diagnostics)
    start, end = r710.runtime.OUTER_WINDOWS["full"]
    components = work.filter(pl.col("date").is_between(start, end)).select(
        "date", "symbol", "ocf_ni", "accrual"
    )
    panel = panel.join(components, on=["date", "symbol"], how="left", validate="1:1")
    base_scores, _ = baseline._score_panel(work)
    return panel, base_scores, {"cash_quality": cash_diagnostics}


def _ordered_diagnostics(value: Any) -> Any:
    """Remove group-by order from diagnostic date lists."""
    if isinstance(value, dict):
        out = {key: _ordered_diagnostics(item) for key, item in value.items()}
        if isinstance(out.get("dates"), list):
            out["dates"] = sorted(out["dates"], key=lambda item: str(item.get("date", "")))
        return out
    if isinstance(value, list):
        return [_ordered_diagnostics(item) for item in value]
    if isinstance(value, float):
        return round(value, 12)
    return value


def _core_score(columns: tuple[str, ...]) -> tuple[pl.Expr, pl.Expr, pl.Expr]:
    numerator = pl.sum_horizontal([pl.col(column) for column in columns])
    denominator = pl.sum_horizontal(
        [pl.col(column).is_not_null().cast(pl.Float64) for column in columns]
    )
    score = pl.when(denominator > 0.0).then(numerator / denominator * 100.0).otherwise(None)
    return numerator, denominator, score


def _with_cash_residual(
    frame: pl.DataFrame,
    *,
    core_columns: tuple[str, ...],
    raw_rank: str,
    field: str,
    weight: float = WEIGHT,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    numerator, denominator, score = _core_score(core_columns)
    work = frame.with_columns(numerator.alias("_core_num"), denominator.alias("_core_den"), score.alias("core_score"))
    raw_residual, residual = f"_{field}_raw", f"_{field}_residual"
    work, diagnostics = r652._residualize_rank_against_core(
        work, raw_rank, raw_residual, residual
    )
    composite = r664._composite_score_expr(
        numerator=pl.col("_core_num")
        + pl.when(pl.col(residual).is_not_null()).then(weight * pl.col(residual)).otherwise(0.0),
        denominator=pl.col("_core_den")
        + pl.when(pl.col(residual).is_not_null()).then(weight).otherwise(0.0),
    )
    return (
        work.with_columns(composite.alias(field)).sort("date", "symbol"),
        _ordered_diagnostics(diagnostics),
    )


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = _base_frame()
    columns = _core_columns()
    scored = panel.with_columns(pl.col(BASELINE_FIELD).alias(BASELINE_FIELD)) if BASELINE_FIELD in panel.columns else panel
    # R714 baseline is the authoritative combined cash-quality score.
    scored = scored.join(
        base_scores.select("date", "symbol", BASELINE_FIELD),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    raw_cash = "_r654_rank_cash_quality_raw"
    reconstruction, _ = _with_cash_residual(
        scored,
        core_columns=columns,
        raw_rank=raw_cash,
        field="_r715_baseline_check",
    )
    max_diff = float(
        reconstruction.select(
            (pl.col("_r715_baseline_check") - pl.col(BASELINE_FIELD)).abs().max()
        ).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R715 baseline reconstruction mismatch: {max_diff}")
    scored = reconstruction
    residual_diagnostics: dict[str, Any] = {}
    for spec in _variant_specs():
        if spec["kind"] == "baseline":
            continue
        field = spec["field"]
        if spec["kind"] == "drop_core":
            remaining = tuple(c for c in columns if c != f"_r635_core_rank_{spec['target']}")
            scored, diag = _with_cash_residual(
                scored, core_columns=remaining, raw_rank=raw_cash, field=field
            )
        elif spec["kind"] == "cash_quality_off":
            _, _, score = _core_score(columns)
            scored = scored.with_columns(score.alias(field))
            diag = {"cash_quality_weight": 0.0}
        elif spec["target"] == "ocf_ni":
            rank = f"_{field}_rank"
            scored = scored.with_columns(
                r652._directional_percentile_expr("ocf_ni", "high").alias(rank)
            )
            scored, diag = _with_cash_residual(
                scored, core_columns=columns, raw_rank=rank, field=field
            )
        elif spec["target"] == "accrual":
            rank = f"_{field}_rank"
            scored = scored.with_columns(
                r652._directional_percentile_expr("accrual", "low").alias(rank)
            )
            scored, diag = _with_cash_residual(
                scored, core_columns=columns, raw_rank=rank, field=field
            )
        else:
            raise RuntimeError(f"R715 unknown variant: {spec}")
        residual_diagnostics[spec["variant"]] = diag

    correlation = baseline.modules()["r713"].adapter._daily_correlation
    component_correlations = {
        "ocf_vs_accrual_raw": correlation(
            scored,
            "_r715_ocf_ni_residual_w0p25_rank",
            "_r715_accrual_low_residual_w0p25_rank",
        ),
        "ocf_vs_accrual_residual": correlation(
            scored,
            "_r715_ocf_ni_residual_w0p25_residual",
            "_r715_accrual_low_residual_w0p25_residual",
        ),
        "ocf_vs_combined_residual": correlation(
            scored,
            "_r715_ocf_ni_residual_w0p25_residual",
            "_r657_rank_cash_quality_residual",
        ),
        "accrual_vs_combined_residual": correlation(
            scored,
            "_r715_accrual_low_residual_w0p25_residual",
            "_r657_rank_cash_quality_residual",
        ),
    }
    fields = [spec["field"] for spec in _variant_specs()]
    score_frame = scored.select("date", "symbol", *fields).sort("date", "symbol")
    loaded = baseline._prepare_loaded(base_scores)
    originals = loaded["prepared_by_window"]
    new_fields = [spec["field"] for spec in _variant_specs() if spec["kind"] != "baseline"]
    prepared: dict[str, Any] = {}
    bindings: dict[str, dict[str, str]] = {}
    for window, original in originals.items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, new_fields)
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            **{
                field: r630_digest(item, field)
                for field in new_fields
            },
        }
    loaded["prepared_by_window"] = prepared
    loaded["score_binding"] = bindings
    loaded["panel"] = score_frame
    diagnostics.update(
        {
            "baseline_reconstruction_max_abs_diff": max_diff,
            "score_fields": fields,
            "variants": list(_variant_specs()),
            "residual_diagnostics": residual_diagnostics,
            "component_daily_rank_correlations": component_correlations,
        }
    )
    return loaded, diagnostics


def r630_digest(prepared: Any, field: str) -> str:
    return r710.source.engine._r630().array_digest(prepared.market_data.fields[field])


def run_rows() -> list[dict[str, Any]]:
    rows = []
    for spec in _variant_specs():
        for base_row in baseline.formal_rows():
            key, row = base_row
            if key != "control":
                continue
            rows.append({**row, "variant": spec["variant"], "field": spec["field"]})
    if len(rows) != 204 or len({(r["variant"], r["window"], r["cost"]) for r in rows}) != 204:
        raise RuntimeError("R715 run grid must contain 17 variants over 12 paths")
    return rows


def _config_digest(loaded: dict[str, Any], engine: Any, row: dict[str, Any]) -> str:
    from app.backtest.evidence import json_digest

    config = engine._config_for(loaded, row["variant"], row["window"], row["cost"])
    strategy = loaded["service"].strategy_engine.get(config.strategy_id)
    effective = loaded["service"]._config_to_dict(config)
    effective["params"] = loaded["service"]._normalize_params(config.params, strategy)
    return json_digest(effective)


def _adapter(variant: str, field: str):
    adapter = baseline.r708.history._private_adapter()
    engine = adapter.engine
    engine.RESEARCH_ID = RESEARCH_ID
    engine.VARIANTS = (variant,)
    engine.CANDIDATE_VARIANT = variant
    engine.CONTROL_VARIANT = "__r715_none__"
    engine.SCORE_FIELD = field
    engine.BASELINE_SCORE_FIELD = field
    adapter.engine = engine
    adapter.VARIANTS = (variant,)
    return adapter, engine


def formal_runs(loaded: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    benchmark = r710.runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    output: dict[tuple[str, str, str], dict[str, Any]] = {}
    for spec in _variant_specs():
        _, engine = _adapter(spec["variant"], spec["field"])
        for row in [r for r in run_rows() if r["variant"] == spec["variant"]]:
            binding = {
                "config": engine._config_for(loaded, spec["variant"], row["window"], row["cost"]),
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
            run["source"] = f"R715 {spec['kind']} {spec['target']}"
            output[(spec["variant"], row["window"], row["cost"])] = run
    if len(output) != 204:
        raise RuntimeError("R715 formal run grid incomplete")
    return output


def analyse(runs: dict[tuple[str, str, str], dict[str, Any]]) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    base = {
        (window, cost): runs[("baseline", window, cost)]
        for window in {r["window"] for r in run_rows()}
        for cost in {r["cost"] for r in run_rows() if r["window"] == window}
    }
    comparisons = []
    details_all = []
    for spec in _variant_specs()[1:]:
        rows = []
        for row in [r for r in run_rows() if r["variant"] == spec["variant"]]:
            current = runs[(spec["variant"], row["window"], row["cost"])]
            control = base[(row["window"], row["cost"])]
            delta = r710.profile_delta(control["profile"], current["profile"])
            summary, details = r710.trade_changes(current, control["trades"], current["trades"])
            rows.append(
                {
                    "window": row["window"],
                    "cost": row["cost"],
                    "delta": delta,
                    "trade_changes": summary,
                }
            )
            details_all.extend(details)
        comparisons.append({"variant": spec["variant"], "kind": spec["kind"], "target": spec["target"], "rows": rows})
    return {"comparisons": comparisons, "baseline": [{"window": k[0], "cost": k[1], "profile": v["profile"]} for k, v in base.items()]}, [
        (PREFIX + "_trade_changes.csv", r710.trade_csv(details_all))
    ]


def standard_validation() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {"status": "not_applicable", "required": False, "reason": "fixed historical ablation"},
        "parameter_mc": {"status": "fixed_frozen", "reason": "17 fixed variants; no parameter search or selection"},
        "artifacts": [],
    }


def preregistration_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    r714_result = baseline.historical_results()
    del r714_result
    configs = []
    for row in run_rows():
        _, engine = _adapter(row["variant"], row["field"])
        configs.append(_config_digest(loaded, engine, row))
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
            "r715_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r715_test_sha256": baseline.sha256(ROOT / "backend/tests/test_research_r715_core_factor_ablation.py"),
            "r715_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r714_preregistration_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.PREREG
            ),
            "r714_result_sha256": baseline.r710.runtime.verify_sidecar(
                baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
            ),
        },
        question="在 R714 当前对照内，逐项剔除核心因子和现金质量成分会怎样改变成本后收益与风险？",
        hypothesis="若某因子有正边际贡献，剔除后训练和全期收益应下降；若主要控制风险，剔除后回撤或波动应恶化。负贡献和风险互补分别保留解释。",
        parameters={
            "plan": PLAN,
            "portfolio_binding_required": True,
            "source_results": {
                "r714_result": baseline.r710.runtime.verify_sidecar(
                    baseline.PREREG.with_name(baseline.PREFIX + "_result.json")
                )
            },
            "control_variant": "baseline",
            "variants": list(_variant_specs()),
            "windows": baseline.r710.runtime.ALL_WINDOWS,
            "run_budget": {"new": 204, "reuse": 0, "runs": run_rows()},
            "execution_config_sha256": configs,
            "score_diagnostics": diagnostics,
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
            "prepared_matrix_binding": {
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": loaded["current_runtime_binding"],
            "standard_validation": standard_validation(),
            "bootstrap": baseline._verified_template()["parameters"]["bootstrap"],
        },
        gates={"known_limits": LIMITS, "formal_chain": {"new_runs": 204, "reuse": 0}, "active_version": None},
        falsification_checks=["只报告剔除和成分差值，不选择最优权重。", "若基准不能由 13 项和现金质量重建则停止。"],
        output_policy=baseline.r710.runtime.output_policy(),
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return baseline.r710.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")


def freeze() -> None:
    loaded, diagnostics = build_scores()
    raw = (json.dumps(preregistration_payload(loaded, diagnostics), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    baseline.r710.source.engine._write_immutable(PREREG, raw)


def report(metrics: dict[str, Any]) -> str:
    lines = ["# R715 核心因子与现金质量成分剔除", "", "固定 R714 当前对照，共 17 个固定变体和 204 条正式路径；不选择赢家。", "", "|变体|全期2x年化差|全期2x超额差|回撤差|Sharpe差|", "|---|---:|---:|---:|---:|"]
    for item in metrics["comparisons"]:
        full = next(r for r in item["rows"] if r["window"] == "full" and r["cost"] == "2x")
        d = full["delta"]
        lines.append(f"|{item['variant']}|{d['annualized_return']:+.2%}|{d['annualized_excess']:+.2%}|{d['max_drawdown']:+.2%}|{d['sharpe']:+.2f}|")
    lines.extend(["", "## 限制", "", *["- " + x for x in LIMITS], ""])
    return "\n".join(lines)


def study(loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
    runs = formal_runs(loaded)
    metrics, attachments = analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    public_runs = []
    for row in run_rows():
        run = runs[(row["variant"], row["window"], row["cost"])]
        public_runs.append(
            {
                **{k: v for k, v in row.items() if k != "field"},
                **{
                    key: run[key]
                    for key in (
                        "run_id",
                        "manifest_path",
                        "manifest_sha256",
                        "formal_evidence",
                        "profile",
                    )
                },
                "curve_sha256": baseline.r710.runtime.canonical_sha256(run["curve"]),
                "trades_sha256": baseline.r710.runtime.canonical_sha256(run["trades"]),
            }
        )
    metrics["runs"] = public_runs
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
        gate_results={"new_formal_run_count": 204, "active_version": None, "selection": None},
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["逐项剔除结果只解释 R714 组合内部，不据此自动调权或删除因子。"],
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
        print(json.dumps({"variants": len(_variant_specs()), "runs": len(run_rows()), "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"])}, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        freeze()
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R715 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


if __name__ == "__main__":
    main()
